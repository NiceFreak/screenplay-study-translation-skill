#!/usr/bin/env python3
"""Create a read-only token usage and artifact-size observation report for a project.

Reports actual LLM runtime usage recorded in `work/logs/llm-usage.jsonl` (tokens,
elapsed time, deterministic prefill counts, slim-I/O byte savings) alongside
local artifact byte/token volume proxies. Contains no hardcoded model price tables
or speculative USD billing estimates.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import audit


TRANSLATED_BATCH_RE = re.compile(
    r"^translated-p(?P<start>\d+)(?:-(?P<end>\d+))?\.json$"
)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_work_dir(project_file: Path, config: dict[str, Any]) -> Path:
    outputs = audit.section(config, "outputs")
    work_dir = audit.resolve_path(project_file, outputs.get("work_dir") or "work")
    return work_dir or project_file.parent / "work"


def output_path(
    project_file: Path, config: dict[str, Any], override: Path | None
) -> Path:
    if override is not None:
        path = override.expanduser()
        return path if path.is_absolute() else project_file.parent / path
    return resolve_work_dir(project_file, config) / "reports" / "cost-report.json"


def estimated_tokens_from_bytes(byte_count: int) -> int:
    # Mixed English/Chinese JSON artifacts have varied token density;
    # 4 bytes/token is a rough volume indicator for local files only.
    return max(1, round(byte_count / 4))


def file_observation(path: Path) -> dict[str, Any]:
    byte_count = path.stat().st_size if path.exists() else 0
    return {
        "path": str(path),
        "exists": path.exists(),
        "bytes": byte_count,
        "estimated_tokens": estimated_tokens_from_bytes(byte_count)
        if path.exists()
        else 0,
    }


def translated_batch_range(path: Path) -> tuple[int, int] | None:
    match = TRANSLATED_BATCH_RE.fullmatch(path.name)
    if match is None:
        return None
    start = int(match.group("start"))
    end = int(match.group("end") or start)
    if end < start:
        return None
    return start, end


def batch_observation(path: Path) -> dict[str, Any]:
    observation = file_observation(path)
    batch_range = translated_batch_range(path)
    if batch_range is not None:
        observation["display_pages"] = {
            "start": batch_range[0],
            "end": batch_range[1],
            "count": batch_range[1] - batch_range[0] + 1,
        }
    try:
        payload = load_json(path)
    except (OSError, json.JSONDecodeError):
        return observation
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if isinstance(entries, list):
        observation["entry_count"] = sum(
            1 for entry in entries if isinstance(entry, dict)
        )
    return observation


def observe_glob(directory: Path, pattern: str) -> list[dict[str, Any]]:
    if not directory.exists():
        return []
    return [
        file_observation(path)
        for path in sorted(directory.glob(pattern))
        if path.is_file()
    ]


def observe_batches(batch_dir: Path) -> list[dict[str, Any]]:
    if not batch_dir.exists():
        return []
    return [
        batch_observation(path)
        for path in sorted(batch_dir.glob("translated-p*.json"))
        if path.is_file()
    ]


def sum_field(items: list[dict[str, Any]], field: str) -> int:
    return sum(int(item.get(field) or 0) for item in items)


def summarize_group(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not items:
        return {"count": 0, "bytes": 0, "estimated_tokens": 0}
    return {
        "count": len(items),
        "bytes": sum_field(items, "bytes"),
        "estimated_tokens": sum_field(items, "estimated_tokens"),
        "average_bytes": round(sum_field(items, "bytes") / len(items)),
        "average_estimated_tokens": round(
            sum_field(items, "estimated_tokens") / len(items)
        ),
    }


def build_runtime_usage_summary(work_dir: Path) -> dict[str, Any]:
    ledger_path = work_dir / "logs" / "llm-usage.jsonl"
    if not ledger_path.exists():
        return {
            "available": False,
            "ledger_path": str(ledger_path),
            "note": "No runtime LLM usage ledger recorded; showing artifact volume observation only.",
        }
    records: list[dict[str, Any]] = []
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            item = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            records.append(item)
    if not records:
        return {"available": False, "ledger_path": str(ledger_path)}

    latest_by_batch: dict[str, dict[str, Any]] = {}
    for rec in records:
        bid = str(rec.get("batch_id") or f"call-{len(latest_by_batch)}")
        latest_by_batch[bid] = rec

    prompt_tokens = sum(int(r.get("prompt_tokens") or 0) for r in records)
    completion_tokens = sum(int(r.get("completion_tokens") or 0) for r in records)
    reasoning_tokens = sum(int(r.get("reasoning_tokens") or 0) for r in records)
    cached_tokens = sum(int(r.get("cached_tokens") or 0) for r in records)
    elapsed_seconds = round(
        sum(float(r.get("elapsed_seconds") or 0.0) for r in records), 3
    )
    local_calls = sum(
        int(r.get("calls") or 1) for r in records if r.get("provider_kind") == "local"
    )
    remote_calls = sum(
        int(r.get("calls") or 1) for r in records if r.get("provider_kind") != "local"
    )

    dedup = list(latest_by_batch.values())
    full_out_bytes = sum(int(r.get("full_batch_bytes") or 0) for r in dedup)
    slim_out_bytes = sum(int(r.get("slim_output_bytes") or 0) for r in dedup)
    out_saved_pct = (
        round((1.0 - slim_out_bytes / full_out_bytes) * 100, 1)
        if full_out_bytes > 0
        else 0.0
    )
    models_used = sorted({str(r.get("model")) for r in records if r.get("model")})
    return {
        "available": True,
        "ledger_path": str(ledger_path),
        "batches_recorded": len(latest_by_batch),
        "records_total": len(records),
        "local_api_calls": local_calls,
        "remote_api_calls": remote_calls,
        "models_used": models_used,
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached_tokens,
        "completion_tokens": completion_tokens,
        "reasoning_tokens": reasoning_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "elapsed_seconds": elapsed_seconds,
        "entries_prefilled": sum(int(r.get("entries_prefilled") or 0) for r in dedup),
        "entries_llm": sum(int(r.get("entries_llm") or 0) for r in dedup),
        "slim_output_bytes": slim_out_bytes,
        "full_batch_bytes": full_out_bytes,
        "slim_output_saved_pct": out_saved_pct,
    }


def build_report(project_file: Path) -> dict[str, Any]:
    config = audit.load_simple_yaml(project_file)
    work_dir = resolve_work_dir(project_file, config)
    outputs = audit.section(config, "outputs")
    source_lines = audit.resolve_path(
        project_file, outputs.get("source_lines") or "work/source-lines.json"
    )
    subtitles_json = audit.resolve_path(
        project_file, outputs.get("subtitles_json") or "work/subtitles.json"
    )
    marker_inventory = audit.resolve_path(
        project_file, outputs.get("marker_inventory") or "work/source-markers.json"
    )
    context_dir = work_dir / "context"
    batch_dir = work_dir / "batches"
    batch_contexts = observe_glob(context_dir, "batch-context-p*.json")
    batches = observe_batches(batch_dir)
    upstream_files = [
        file_observation(path)
        for path in (
            source_lines,
            subtitles_json,
            marker_inventory,
            work_dir / "style-profile.json",
        )
        if path is not None
    ]
    groups = {
        "upstream_artifacts": summarize_group(upstream_files),
        "batch_contexts": summarize_group(batch_contexts),
        "translated_batches": summarize_group(batches),
    }
    total_tokens = sum(
        int(group.get("estimated_tokens") or 0) for group in groups.values()
    )
    runtime_usage = build_runtime_usage_summary(work_dir)
    return {
        "version": 2,
        "kind": "cost_observation_report",
        "project": {
            "project_file": str(project_file),
            "title": audit.section(config, "project").get("title"),
            "chinese_title": audit.section(config, "project").get("chinese_title"),
        },
        "runtime_usage": runtime_usage,
        "estimate_basis": {
            "method": "artifact_bytes_divided_by_4",
            "scope": "local file volume indicator only; not LLM billing or API token usage",
        },
        "summary": {
            "artifact_proxy_tokens_total": total_tokens,
            "groups": groups,
        },
        "artifacts": {
            "upstream_artifacts": upstream_files,
            "batch_contexts": batch_contexts,
            "translated_batches": batches,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create a read-only runtime token usage and artifact-volume report."
    )
    parser.add_argument("project", type=Path, help="Path to project.yaml.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    project_file = args.project.expanduser().resolve()
    config = audit.load_simple_yaml(project_file)
    report = build_report(project_file)
    out_path = output_path(project_file, config, args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"INFO cost_report {out_path}")
    runtime_usage = report.get("runtime_usage") or {}
    if runtime_usage.get("available"):
        print(
            f"INFO runtime_usage tokens={runtime_usage['total_tokens']} "
            f"prompt={runtime_usage['prompt_tokens']} "
            f"completion={runtime_usage['completion_tokens']} "
            f"local_calls={runtime_usage['local_api_calls']} "
            f"remote_calls={runtime_usage['remote_api_calls']} "
            f"elapsed_s={runtime_usage['elapsed_seconds']} "
            f"out_saved_pct={runtime_usage['slim_output_saved_pct']}"
        )
    print(
        f"INFO artifact_proxy_tokens {report['summary']['artifact_proxy_tokens_total']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

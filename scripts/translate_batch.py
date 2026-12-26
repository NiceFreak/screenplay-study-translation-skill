#!/usr/bin/env python3
"""Standalone slim-I/O batch translator (LM Studio / OpenAI-compatible) with real usage ledger."""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import audit
import draft_batch
import package_batch_context
import plan_batches
import slim_batch_io
import stage_gate
import validate_batch


DEFAULT_LOCAL_BASE_URL = "http://127.0.0.1:1234/v1"
MAX_PENDING_PER_CHUNK = 36
CHUNK_CONTEXT_OVERLAP = 3
THINK_RE = re.compile(r"<think>.*?</think>", re.S)
FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S)

SYSTEM_PROMPT = """你是资深影视剧本学习版译者。请根据输入的紧凑剧本批次数据，将所有未预填（无 "pre" 字段）的条目译为高质量中文。

硬性规范：
1. 仅输出合法 JSON 对象：{"items": [{"id": "条目id", "zh": "中文译文", "sub": "字幕标签(仅当has_subtitles为true且t为dialogue时必填)", "note": "可选字幕注释"}]}。不要输出已带 "pre" 的条目，不要输出任何解释文字。
2. 非对白是学习版核心：动作描写(action)必须保留电影画面感、镜头调度、节奏与潜台词，严禁缩略成干瘪摘要；多行折行动作/括号提示需结合相邻行顺畅衔接。
3. 格式标记必须完整汉化，严禁在 zh 中残留英文格式词：
   - INT. -> 内景。 / EXT. -> 外景。 / INT./EXT. -> 内/外景。
   - (V.O.) -> （旁白）或沿用 anchor_examples 惯例；(O.S.) -> （离画）；(O.C.) -> （离镜）；(CONT'D) -> （续）；(MORE) -> （下页续）
   - CUT TO: -> 切至：；DISSOLVE TO: -> 叠化至：；INSERT SHOT -> 插入镜头
4. 行内标记（按需克制且准确使用）：
   - 人物名、地名、机构/组织名、特殊物件专名统一用 __专名__（角色提示行、场景标题地点、人物首次出场必标，严格遵守 terms 术语表；严禁给机构名或地名误加书名号《》）。
   - 原文大写/粗体强调词用 **强调**；原文斜体用 *斜体*。
   - 音效提示、银幕字幕/字幕卡(SUPER/CHYRON/TITLE)、镜头术语可用 [[说明]]。
   - 若条目带 "rev": true（源行尾有修订星号 *），译文末尾必须保留 [[*]]。
5. 当 has_subtitles 为 true 时，所有 t=="dialogue" 的条目必须按“完整发言表达单元(unit)”判定 sub 字段（三选一）：
   - "字幕匹配"：剧本台词与候选字幕(sub_cands)语义一致 -> 直接复用候选字幕中的地道中文（跨行台词按行自然切分对齐，勿在多行重复整句）。
   - "字幕差异"：候选字幕确实对应同一时刻发言，但成片改写了信息/语气/潜台词 -> 忠实翻译【剧本英文原句】，标为 "字幕差异"。
   - "字幕未见"：sub_cands 为空，或候选字幕其实是上下文另一句无关台词（仅撞了人名/关键词） -> 按角色口吻忠实翻译剧本英文原句，标为 "字幕未见"。
   - 若 subtitle_annotations 中有与本批某处专名/设定对应的译注，在该首次出现条目附加 "note": "<原注释文本>"（必须完整保留原注释句子）。
   - 严禁把“字幕匹配/字幕差异/字幕未见”写进 zh 文本内部。
   - 当 has_subtitles 为 false 时，严禁输出 sub 字段。"""


def is_local_url(url: str) -> bool:
    lowered = url.lower()
    return "127.0.0.1" in lowered or "localhost" in lowered or "::1" in lowered


def resolve_work_dir(project_file: Path, config: dict[str, Any]) -> Path:
    outputs = audit.section(config, "outputs")
    return (
        audit.resolve_path(project_file, outputs.get("work_dir") or "work")
        or project_file.parent / "work"
    )


def read_lock_payload(lock_path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def owner_is_running(pid: int) -> bool:
    """Report whether the process that created the lock still exists.

    Signal 0 only probes for existence. On Windows os.kill would terminate the
    process, so treat every owner as running there and leave clearing to
    --unlock.
    """
    if os.name != "posix":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def lock_owner_state(lock_path: Path) -> tuple[str, dict[str, Any]]:
    """Classify the lock file owner as 'running', 'stale', or 'unknown'."""
    payload = read_lock_payload(lock_path)
    pid = payload.get("pid")
    if isinstance(pid, int) and pid > 0:
        return ("running" if owner_is_running(pid) else "stale"), payload
    return "unknown", payload


def lock_blocked_message(lock_path: Path, state: str, payload: dict[str, Any]) -> str:
    if state == "running":
        return (
            "Workspace locked by another translation process: "
            f"{lock_path} {json.dumps(payload, ensure_ascii=False)}"
        )
    if state == "stale":
        return (
            f"Workspace lock is stale: {lock_path} owner pid {payload.get('pid')} "
            f"(started {payload.get('started_at')}) is no longer running. "
            "If no other translation is using this project, re-run with --unlock "
            "to clear it."
        )
    return (
        f"Workspace lock has no readable owner: {lock_path}. "
        "If no other translation is using this project, re-run with --unlock "
        "to clear it."
    )


def clear_stale_lock(lock_path: Path) -> int:
    if not lock_path.exists():
        print(f"INFO no workspace lock to clear path={lock_path}", flush=True)
        return 0
    state, payload = lock_owner_state(lock_path)
    if state == "running":
        print(
            "FAIL workspace lock owner is still running: "
            f"{lock_path} {json.dumps(payload, ensure_ascii=False)}",
            file=sys.stderr,
            flush=True,
        )
        return 1
    lock_path.unlink()
    print(f"INFO cleared {state} workspace lock path={lock_path}", flush=True)
    return 0


class ExclusiveLock:
    """Atomic file lock preventing concurrent batch writers in the same workspace."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self.acquired = False

    def __enter__(self) -> "ExclusiveLock":
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {
                "pid": os.getpid(),
                "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            }
        )
        try:
            fd = os.open(
                str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644
            )
        except FileExistsError as exc:
            state, existing = lock_owner_state(self.lock_path)
            raise RuntimeError(
                lock_blocked_message(self.lock_path, state, existing)
            ) from exc
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        self.acquired = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.acquired:
            try:
                self.lock_path.unlink()
            except OSError:
                pass


def detect_default_model(base_url: str, timeout: int = 10) -> str:
    models_url = f"{base_url.rstrip('/')}/models"
    req = urllib.request.Request(models_url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    items = payload.get("data") or []
    for item in items:
        if isinstance(item, dict):
            mid = str(item.get("id") or "")
            if mid and "embed" not in mid.lower() and "vl" not in mid.lower():
                return mid
    if items and isinstance(items[0], dict) and items[0].get("id"):
        return str(items[0]["id"])
    raise RuntimeError(f"No models returned by {models_url}")


def parse_llm_items(raw_text: str) -> list[dict[str, Any]]:
    cleaned = THINK_RE.sub("", raw_text).strip()
    fence = FENCE_RE.search(cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    parsed: Any = None
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start_obj = cleaned.find("{")
        end_obj = cleaned.rfind("}")
        if start_obj != -1 and end_obj > start_obj:
            parsed = json.loads(cleaned[start_obj : end_obj + 1])
        else:
            raise
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    if isinstance(parsed, dict):
        items = parsed.get("items") or parsed.get("entries") or []
        if isinstance(items, list):
            return [item for item in items if isinstance(item, dict)]
    raise ValueError("LLM JSON must contain an 'items' list")


def call_chat_completion(
    *,
    base_url: str,
    model: str,
    api_key: str | None,
    system_prompt: str,
    user_payload: dict[str, Any],
    temperature: float,
    max_tokens: int,
    timeout: int,
    disable_reasoning: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    endpoint = f"{base_url.rstrip('/')}/chat/completions"
    user_content = json.dumps(user_payload, ensure_ascii=False, separators=(",", ":"))
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if disable_reasoning:
        body["reasoning_effort"] = "none"

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    t0 = time.monotonic()
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        response_data = json.loads(resp.read().decode("utf-8"))
    elapsed = round(time.monotonic() - t0, 3)

    content = response_data["choices"][0]["message"]["content"]
    usage = response_data.get("usage") or {}
    comp_details = usage.get("completion_tokens_details") or {}
    prompt_details = usage.get("prompt_tokens_details") or {}
    metrics = {
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or 0),
        "reasoning_tokens": int(comp_details.get("reasoning_tokens") or 0),
        "cached_tokens": int(prompt_details.get("cached_tokens") or 0),
        "elapsed_seconds": elapsed,
        "user_payload_bytes": len(user_content.encode("utf-8")),
        "raw_response_bytes": len(str(content).encode("utf-8")),
    }
    return parse_llm_items(str(content)), metrics


def chunk_flow(
    flow: list[dict[str, Any]], max_pending: int = MAX_PENDING_PER_CHUNK
) -> list[list[dict[str, Any]]]:
    pending_total = sum(1 for item in flow if "pre" not in item)
    if pending_total <= max_pending:
        return [flow]
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    pending_count = 0
    for item in flow:
        current.append(item)
        if "pre" not in item:
            pending_count += 1
        if pending_count >= max_pending:
            chunks.append(current)
            overlap_tail = [copy.deepcopy(x) for x in current[-CHUNK_CONTEXT_OVERLAP:]]
            for ctx in overlap_tail:
                ctx.setdefault("pre", "（上文衔接参考，勿重复输出）")
            current = overlap_tail
            pending_count = 0
    if any("pre" not in item for item in current):
        chunks.append(current)
    return chunks


def failed_entry_ids_from_findings(
    findings: list[validate_batch.Finding], entries: list[dict[str, Any]]
) -> tuple[set[str], list[str]]:
    id_set = {str(e.get("id")) for e in entries if isinstance(e, dict) and e.get("id")}
    failed_ids: set[str] = set()
    reasons: list[str] = []
    for finding in findings:
        if finding.level != "FAIL":
            continue
        reasons.append(finding.render())
        for token in re.findall(r"p\d{3}-[em]\d{3}", finding.message):
            if token in id_set:
                failed_ids.add(token)
        idx_match = re.search(r"entries\[(\d+)\]", finding.message)
        if idx_match:
            idx = int(idx_match.group(1))
            if 0 <= idx < len(entries):
                eid = str(entries[idx].get("id") or "")
                if eid:
                    failed_ids.add(eid)
    return failed_ids, reasons


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f".tmp.{os.getpid()}.json")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(tmp_path, path)


def load_or_create_context_and_draft(
    project_file: Path, config: dict[str, Any], start: int, end: int
) -> tuple[dict[str, Any], dict[str, Any], Path]:
    confirmed, lines = stage_gate.check_stage2_confirmation(project_file, config)
    if not confirmed:
        raise RuntimeError(
            "Stage 2 signal confirmation required before translation: "
            + "; ".join(lines)
        )
    work_dir = resolve_work_dir(project_file, config)
    context_path = work_dir / "context" / f"batch-context-p{start:03d}-{end:03d}.json"
    if context_path.exists():
        package = json.loads(context_path.read_text(encoding="utf-8"))
    else:
        package = package_batch_context.build_package(
            project_file, config, start, end, overlap=1, include_source_rows=False
        )
        atomic_write_json(context_path, package)

    rows = draft_batch.load_source_lines(project_file, config)
    _inv_path, inventory = audit.load_marker_inventory(project_file, config)
    markers = (inventory or {}).get("markers") or []
    draft = draft_batch.batch_from_lines(
        project_file, config, rows, markers, start, end
    )
    return draft, package, context_path


def translate_one_batch(
    *,
    project_file: Path,
    config: dict[str, Any],
    start: int,
    end: int,
    base_url: str,
    model: str,
    api_key: str | None,
    temperature: float,
    max_tokens: int,
    timeout: int,
    disable_reasoning: bool,
    overwrite: bool,
) -> dict[str, Any]:
    work_dir = resolve_work_dir(project_file, config)
    batch_id = f"translated-p{start:03d}-{end:03d}"
    out_path = work_dir / "batches" / f"{batch_id}.json"
    local_terms_path = project_file.parent / "references" / "terminology.md"
    project_terms = (
        validate_batch.load_project_terms(local_terms_path)
        if local_terms_path.exists()
        else {}
    )

    if out_path.exists() and not overwrite:
        existing = json.loads(out_path.read_text(encoding="utf-8"))
        findings = validate_batch.validate_batch(
            existing,
            final=True,
            batch_path=out_path,
            terminology_path=local_terms_path if local_terms_path.exists() else None,
        )
        if not any(f.level == "FAIL" for f in findings):
            print(f"SKIP {batch_id} already_valid path={out_path}", flush=True)
            return {"status": "skipped", "batch_id": batch_id, "path": str(out_path)}

    draft, package, context_path = load_or_create_context_and_draft(
        project_file, config, start, end
    )
    slim_payload, prefilled_map, unit_entries = slim_batch_io.build_slim_payload(
        project_file, draft, package, project_terms
    )
    chunks = chunk_flow(slim_payload["flow"])

    llm_items_by_id: dict[str, dict[str, Any]] = {}
    agg_metrics = {
        "calls": 0,
        "repair_calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "reasoning_tokens": 0,
        "cached_tokens": 0,
        "elapsed_seconds": 0.0,
        "slim_input_bytes": 0,
        "slim_output_bytes": 0,
    }

    for chunk in chunks:
        chunk_payload = {**slim_payload, "flow": chunk}
        items, metrics = call_chat_completion(
            base_url=base_url,
            model=model,
            api_key=api_key,
            system_prompt=SYSTEM_PROMPT,
            user_payload=chunk_payload,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            disable_reasoning=disable_reasoning,
        )
        for item in items:
            eid = str(item.get("id") or "")
            if eid:
                llm_items_by_id[eid] = item
        agg_metrics["calls"] += 1
        agg_metrics["prompt_tokens"] += metrics["prompt_tokens"]
        agg_metrics["completion_tokens"] += metrics["completion_tokens"]
        agg_metrics["reasoning_tokens"] += metrics["reasoning_tokens"]
        agg_metrics["cached_tokens"] += metrics["cached_tokens"]
        agg_metrics["elapsed_seconds"] = round(
            agg_metrics["elapsed_seconds"] + metrics["elapsed_seconds"], 3
        )
        agg_metrics["slim_input_bytes"] += metrics["user_payload_bytes"]
        agg_metrics["slim_output_bytes"] += metrics["raw_response_bytes"]

    assembled = slim_batch_io.reconstruct_translated_batch(
        draft, package, prefilled_map, llm_items_by_id, unit_entries, batch_id
    )
    findings = validate_batch.validate_batch(
        assembled,
        final=True,
        batch_path=out_path,
        terminology_path=local_terms_path if local_terms_path.exists() else None,
    )

    if any(f.level == "FAIL" for f in findings):
        failed_ids, reasons = failed_entry_ids_from_findings(
            findings, assembled["entries"]
        )
        if failed_ids:
            repair_flow = [
                {
                    **item,
                    **(
                        {}
                        if item["id"] in failed_ids
                        else {
                            "pre": llm_items_by_id.get(item["id"], {}).get("zh")
                            or item.get("pre", "")
                        }
                    ),
                }
                for item in slim_payload["flow"]
                if item["id"] in failed_ids
            ]
            for r_item in repair_flow:
                r_item.pop("pre", None)
            repair_payload = {
                **slim_payload,
                "flow": repair_flow,
                "repair_instructions": {
                    "target_ids": sorted(failed_ids),
                    "validation_errors": reasons,
                },
            }
            r_items, r_metrics = call_chat_completion(
                base_url=base_url,
                model=model,
                api_key=api_key,
                system_prompt=SYSTEM_PROMPT,
                user_payload=repair_payload,
                temperature=max(0.1, temperature - 0.1),
                max_tokens=max_tokens,
                timeout=timeout,
                disable_reasoning=disable_reasoning,
            )
            for item in r_items:
                eid = str(item.get("id") or "")
                if eid:
                    llm_items_by_id[eid] = item
            agg_metrics["calls"] += 1
            agg_metrics["repair_calls"] += 1
            agg_metrics["prompt_tokens"] += r_metrics["prompt_tokens"]
            agg_metrics["completion_tokens"] += r_metrics["completion_tokens"]
            agg_metrics["reasoning_tokens"] += r_metrics["reasoning_tokens"]
            agg_metrics["cached_tokens"] += r_metrics["cached_tokens"]
            agg_metrics["elapsed_seconds"] = round(
                agg_metrics["elapsed_seconds"] + r_metrics["elapsed_seconds"], 3
            )
            agg_metrics["slim_input_bytes"] += r_metrics["user_payload_bytes"]
            agg_metrics["slim_output_bytes"] += r_metrics["raw_response_bytes"]

            assembled = slim_batch_io.reconstruct_translated_batch(
                draft, package, prefilled_map, llm_items_by_id, unit_entries, batch_id
            )
            findings = validate_batch.validate_batch(
                assembled,
                final=True,
                batch_path=out_path,
                terminology_path=local_terms_path
                if local_terms_path.exists()
                else None,
            )

    fails = [f.render() for f in findings if f.level == "FAIL"]
    warns = [f.render() for f in findings if f.level == "WARN"]
    if fails:
        failure_log = work_dir / "logs" / "translation-failures.jsonl"
        append_jsonl(
            failure_log,
            {
                "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                "batch_id": batch_id,
                "model": model,
                "fails": fails,
                "warns": warns,
            },
        )
        raise RuntimeError(f"{batch_id} failed final validation: {'; '.join(fails)}")

    atomic_write_json(out_path, assembled)
    full_context_bytes = context_path.stat().st_size if context_path.exists() else 0
    full_batch_bytes = out_path.stat().st_size
    output_saved_pct = (
        round((1.0 - agg_metrics["slim_output_bytes"] / full_batch_bytes) * 100, 1)
        if full_batch_bytes > 0
        else 0.0
    )

    usage_record = {
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        "batch_id": batch_id,
        "display_pages": {"start": start, "end": end},
        "provider_kind": "local" if is_local_url(base_url) else "remote",
        "model": model,
        "entries_total": len(draft.get("entries") or []),
        "entries_prefilled": len(prefilled_map),
        "entries_llm": len(draft.get("entries") or []) - len(prefilled_map),
        "full_context_bytes": full_context_bytes,
        "full_batch_bytes": full_batch_bytes,
        "output_bytes_saved_pct": output_saved_pct,
        **agg_metrics,
        "warning_count": len(warns),
    }
    append_jsonl(work_dir / "logs" / "llm-usage.jsonl", usage_record)
    print(
        f"PASS {batch_id} entries={usage_record['entries_total']} "
        f"(prefilled={usage_record['entries_prefilled']} llm={usage_record['entries_llm']}) "
        f"out_saved={output_saved_pct}% "
        f"tokens={agg_metrics['prompt_tokens']}in/{agg_metrics['completion_tokens']}out "
        f"time={agg_metrics['elapsed_seconds']}s warns={len(warns)}",
        flush=True,
    )
    return {"status": "translated", **usage_record, "path": str(out_path)}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Translate screenplay batches via slim-I/O OpenAI-compatible API."
    )
    parser.add_argument("project", type=Path, help="Path to project.yaml.")
    parser.add_argument("--display-page-start", type=int)
    parser.add_argument("--display-page-end", type=int)
    parser.add_argument(
        "--all-planned",
        action="store_true",
        help="Translate all planned 5-10 page ranges sequentially with checkpoint resume.",
    )
    parser.add_argument("--base-url", default=DEFAULT_LOCAL_BASE_URL)
    parser.add_argument(
        "--model", help="Model ID (auto-detected on local server if omitted)."
    )
    parser.add_argument(
        "--api-key-env",
        default="OPENAI_API_KEY",
        help="Environment variable name holding API key for remote endpoints.",
    )
    parser.add_argument("--temperature", type=float, default=0.3)
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument(
        "--allow-reasoning",
        action="store_true",
        help="Do not send reasoning_effort='none'.",
    )
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--unlock",
        action="store_true",
        help=(
            "Clear a leftover .translate.lock and exit; refuses while its owner "
            "process is still running."
        ),
    )
    args = parser.parse_args()

    project_file = args.project.expanduser().resolve()
    config = audit.load_simple_yaml(project_file)
    work_dir = resolve_work_dir(project_file, config)
    lock_path = work_dir / ".translate.lock"
    if args.unlock:
        return clear_stale_lock(lock_path)

    ranges: list[tuple[int, int]] = []
    if args.all_planned:
        plan = plan_batches.build_plan(
            project_file, plan_batches.DEFAULT_MIN_PAGES, plan_batches.DEFAULT_MAX_PAGES
        )
        ranges = [
            (int(r["display_page_start"]), int(r["display_page_end"]))
            for r in plan.get("ranges") or []
        ]
    elif args.display_page_start is not None and args.display_page_end is not None:
        if args.display_page_start > args.display_page_end:
            parser.error("--display-page-start must be <= --display-page-end")
        ranges = [(args.display_page_start, args.display_page_end)]
    else:
        parser.error("Provide --display-page-start/--display-page-end or --all-planned")

    model = args.model or detect_default_model(args.base_url)
    api_key = (
        os.environ.get(args.api_key_env) if not is_local_url(args.base_url) else None
    )
    disable_reasoning = is_local_url(args.base_url) and not args.allow_reasoning

    with ExclusiveLock(lock_path):
        for idx, (start, end) in enumerate(ranges, start=1):
            print(
                f"== [{idx}/{len(ranges)}] p{start:03d}-{end:03d} model={model}",
                flush=True,
            )
            translate_one_batch(
                project_file=project_file,
                config=config,
                start=start,
                end=end,
                base_url=args.base_url,
                model=model,
                api_key=api_key,
                temperature=args.temperature,
                max_tokens=args.max_tokens,
                timeout=args.timeout,
                disable_reasoning=disable_reasoning,
                overwrite=args.overwrite,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

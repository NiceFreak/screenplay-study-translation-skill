#!/usr/bin/env python3
"""Regression checks for slim_batch_io, translate_batch, repair retry, and runtime cost ledger.

Synthetic test fixture — contains no copyrighted screenplay or subtitle content.
"""

from __future__ import annotations

from pathlib import Path

from smoke_checks.common import SCRIPTS_DIR, SmokeCheck

HARNESS_CODE = """# Synthetic test fixture — contains no copyrighted screenplay or subtitle content.
from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPTS_DIR = Path(sys.argv[1])
WORK_ROOT = Path(sys.argv[2])
PYTHON = sys.argv[3]
sys.path.insert(0, str(SCRIPTS_DIR))

import make_demo_pdf_helper  # created below


class MockLLMState:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.fail_first_p002 = True


STATE = MockLLMState()

MOCK_TRANSLATIONS = {
    "EXT. PIER - DAWN": ("外景。__灰锚码头__ — 黎明", None),
    "Grey light. The flat water looks wrong. *": ("[[灰蒙蒙的天光。平得反常的水面透着古怪。 [[*]]]]", None),
    "(lowering her voice)": ("（压低声音）", None),
    "We should lock the sluice gate": ("我们现在就得锁死水闸，", "字幕匹配"),
    "before the second bell.": ("赶在第二遍钟声敲响之前。", None),  # tests unit label propagation!
    "The ledger lists four sunken crates, not six.": ("账本上记的是四只沉箱，不是六只。", "字幕差异"),
    "Nobody audits a flooded cellar.": ("字幕未见：没人会去查一间淹了水的地窖。", "字幕未见"),  # tests leading-label strip!
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:
        if self.path.endswith("/models"):
            body = json.dumps({"data": [{"id": "synthetic-local-26b"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        STATE.calls.append(payload)
        user_data = json.loads(payload["messages"][1]["content"])
        flow = user_data["flow"]

        # Verify reasoning_effort='none' is sent automatically for local server
        if payload.get("reasoning_effort") != "none":
            raise AssertionError("Expected reasoning_effort='none' for local endpoint")

        # Verify prefilled items have 'pre' and are NOT requested when repairing
        is_repair = "repair_instructions" in user_data
        items = []
        for entry in flow:
            if "pre" in entry:
                continue
            src = entry["src"]
            eid = entry["id"]
            if src == "We should lock the sluice gate" and not is_repair:
                if not entry.get("sub_cands"):
                    raise AssertionError("Regression: dialogue after parenthetical lost sub_cands!")
            if STATE.fail_first_p002 and not is_repair and src.startswith("EXT. PIER"):
                # Deliberately trigger raw_format_marker FAIL on pass 1 to test targeted repair
                items.append({"id": eid, "zh": "EXT. 灰锚码头"})
                continue
            zh, sub = MOCK_TRANSLATIONS.get(src, (f"合成译文：{src}", "字幕未见"))
            out = {"id": eid, "zh": zh}
            if user_data.get("has_subtitles") and entry["t"] == "dialogue" and sub:
                out["sub"] = sub
            if "pier" in src.lower() and user_data.get("subtitle_annotations"):
                out["note"] = "字幕注：顶部合成注释甲"
            items.append(out)

        if STATE.fail_first_p002 and not is_repair:
            STATE.fail_first_p002 = False

        content_str = json.dumps({"items": items}, ensure_ascii=False)
        resp = {
            "choices": [{"message": {"content": "<think>ignored</think>\\n```json\\n" + content_str + "\\n```"}}],
            "usage": {
                "prompt_tokens": 420 if not is_repair else 150,
                "completion_tokens": 110 if not is_repair else 30,
                "total_tokens": 530 if not is_repair else 180,
                "completion_tokens_details": {"reasoning_tokens": 0},
                "prompt_tokens_details": {"cached_tokens": 200 if is_repair else 0},
            },
        }
        raw = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if res.returncode != 0:
        raise SystemExit(f"Command failed ({cmd}):\\nSTDOUT:\\n{res.stdout}\\nSTDERR:\\n{res.stderr}")
    return res


def main() -> None:
    proj_dir = WORK_ROOT / "slim-proj"
    run_cmd([PYTHON, str(SCRIPTS_DIR / "init_project.py"), str(proj_dir), "--title", "Synthetic Pier", "--chinese-title", "合成码头"])
    pdf_path = proj_dir / "inputs" / "screenplay.pdf"
    ass_path = proj_dir / "inputs" / "subtitles.ass"
    make_demo_pdf_helper.write_fixture_inputs(pdf_path, ass_path)

    proj_yaml = proj_dir / "project.yaml"
    yaml_text = proj_yaml.read_text(encoding="utf-8")
    yaml_text = yaml_text.replace("subtitles: null", f"subtitles: {ass_path}")
    yaml_text = yaml_text.replace("displayed_page_offset: 0", "displayed_page_offset: -1")
    proj_yaml.write_text(yaml_text, encoding="utf-8")

    # Project-local terminology so character names prefill deterministically
    (proj_dir / "references" / "terminology.md").write_text(
        "# Project Terminology\\n\\n| English | Chinese | Notes |\\n|---|---|---|\\n"
        "| MARA | 玛拉 | Lead |\\n| ELIAS | 埃利亚斯 | Radio voice |\\n| PIER | 灰锚码头 | Location |\\n",
        encoding="utf-8",
    )

    run_cmd([PYTHON, str(SCRIPTS_DIR / "extract_pdf.py"), str(proj_yaml)])
    run_cmd([PYTHON, str(SCRIPTS_DIR / "parse_subtitles.py"), str(ass_path), "--output", str(proj_dir / "work" / "subtitles.json")])
    run_cmd([PYTHON, str(SCRIPTS_DIR / "scan_markers.py"), str(proj_yaml)])
    run_cmd([PYTHON, str(SCRIPTS_DIR / "validate_sample.py"), str(proj_yaml)])
    run_cmd([PYTHON, str(SCRIPTS_DIR / "confirm_stage2.py"), str(proj_yaml)])
    run_cmd([PYTHON, str(SCRIPTS_DIR / "build_style_profile.py"), str(proj_dir / "work" / "source-lines.json"), "--output", str(proj_dir / "work" / "style-profile.json")])

    # Seed approved Batch 1 (p001-001) using custom tag convention （画外音） & （接前）
    batch1 = {
        "version": 1,
        "batch_id": "translated-p001-001",
        "source_pages": {"start": 1, "end": 1},
        "has_subtitles": True,
        "entries": [
            {
                "id": "p001-e001",
                "type": "scene_heading",
                "pdf_page": 2,
                "display_page": 1,
                "source": "INT. TIDE STATION - NIGHT",
                "translation": "内景。__潮汐站__ — 夜",
                "markers": [
                    {"type": "scene_no", "text": "1", "scene_no": "1", "position": "left"},
                    {"type": "scene_no", "text": "1", "scene_no": "1", "position": "right"},
                ],
            },
            {
                "id": "p001-e002",
                "type": "character",
                "pdf_page": 2,
                "display_page": 1,
                "source": "ELIAS (V.O.)",
                "translation": "__埃利亚斯__（画外音）",
                "markers": [{"type": "voice_or_position", "text": "(V.O.)"}],
            },
            {
                "id": "p001-e003",
                "type": "character",
                "pdf_page": 2,
                "display_page": 1,
                "source": "MARA (CONT'D)",
                "translation": "__玛拉__（接前）",
                "markers": [{"type": "contd", "text": "(CONT'D)"}],
            },
            {
                "id": "p001-e004",
                "type": "dialogue",
                "pdf_page": 2,
                "display_page": 1,
                "source": " Tide gauge holds steady.",
                "translation": "潮位计读数还稳着。",
                "subtitle_label": "字幕未见",
            },
        ],
    }
    b1_path = proj_dir / "work" / "batches" / "translated-p001-001.json"
    b1_path.parent.mkdir(parents=True, exist_ok=True)
    b1_path.write_text(json.dumps(batch1, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}/v1"

    try:
        # 1. Translate Batch 2 (p002-002): triggers 1 targeted repair + prefill + style anchor inheritance
        res1 = run_cmd([
            PYTHON,
            str(SCRIPTS_DIR / "translate_batch.py"),
            str(proj_yaml),
            "--display-page-start", "2",
            "--display-page-end", "2",
            "--base-url", base_url,
        ])
        if "PASS translated-p002-002" not in res1.stdout:
            raise SystemExit("Expected PASS line in stdout: " + res1.stdout)
        if len(STATE.calls) != 2:
            raise SystemExit(f"Expected initial call + 1 targeted repair call, got {len(STATE.calls)}")

        # Repair call should ONLY carry the 1 failed scene heading entry
        repair_user = json.loads(STATE.calls[1]["messages"][1]["content"])
        if len(repair_user["flow"]) != 1:
            raise SystemExit(f"Expected targeted repair of 1 entry, got {len(repair_user['flow'])}")

        b2_path = proj_dir / "work" / "batches" / "translated-p002-002.json"
        b2 = json.loads(b2_path.read_text(encoding="utf-8"))
        by_src = {e["source"]: e for e in b2["entries"]}

        # Verify Batch 1 style anchor convention （画外音） and （接前） was inherited by prefill!
        if by_src["ELIAS (V.O.)"]["translation"] != "__埃利亚斯__（画外音）":
            raise SystemExit(f"Unexpected V.O. prefill: {by_src['ELIAS (V.O.)']}")
        contd_entry = by_src["MARA (CONT'D)"]
        if contd_entry["translation"] != "__玛拉__（接前）":
            raise SystemExit(f"Unexpected CONT'D prefill: {contd_entry}")
        if by_src["CUT TO:"]["translation"] != "切至：":
            raise SystemExit("Expected CUT TO: prefill")
        if by_src["OMITTED"]["translation"] != "本场删去":
            raise SystemExit("Expected OMITTED prefill")
        rev_zh = by_src["Grey light. The flat water looks wrong. *"]["translation"]
        if not rev_zh.endswith("[[*]]") or rev_zh.count("[[*]]") != 1:
            raise SystemExit(f"Expected single trailing revision asterisk [[*]], got: {rev_zh}")
        if by_src["before the second bell."].get("subtitle_label") != "字幕匹配":
            raise SystemExit("Expected expression-unit subtitle_label propagation across multi-row turn")
        if by_src["before the second bell."].get("subtitle_start") != 12.5:
            raise SystemExit(f"Expected timestamp attachment on matched dialogue: {by_src['before the second bell.']}")
        if "字幕未见" in by_src["Nobody audits a flooded cellar."]["translation"]:
            raise SystemExit("Expected leading duplicate subtitle label stripped from translation text")

        # 2. Checkpoint skip test: re-running without --overwrite must make 0 additional LLM calls
        calls_before = len(STATE.calls)
        res2 = run_cmd([
            PYTHON,
            str(SCRIPTS_DIR / "translate_batch.py"),
            str(proj_yaml),
            "--display-page-start", "2",
            "--display-page-end", "2",
            "--base-url", base_url,
        ])
        if "SKIP translated-p002-002" not in res2.stdout or len(STATE.calls) != calls_before:
            raise SystemExit("Expected checkpoint skip with zero new API calls")

        # 3. Verify cost_report.py includes runtime_usage with local_api_calls=2, no fake USD table, saved >= 45%
        run_cmd([PYTHON, str(SCRIPTS_DIR / "cost_report.py"), str(proj_yaml)])
        cost_data = json.loads((proj_dir / "work" / "reports" / "cost-report.json").read_text(encoding="utf-8"))
        rt = cost_data.get("runtime_usage") or {}
        if "cost_estimate" in cost_data or "observed_remote_usd" in rt:
            raise SystemExit(f"Expected obsolete USD billing fields removed, got: {cost_data}")
        if not rt.get("available") or rt.get("local_api_calls") != 2 or rt.get("total_tokens") != 710:
            raise SystemExit(f"Unexpected runtime_usage: {rt}")
        if rt.get("slim_output_saved_pct", 0.0) < 45.0:
            raise SystemExit(f"Expected significant slim output byte savings, got {rt}")

        # 4. Regression gate: stale init_project reader_notes ('未提供参考字幕') + active subtitles/divergence MUST FAIL audit.py!
        merged_path = proj_dir / "work" / "batches" / "translated-p001-002.json"
        run_cmd([
            PYTHON,
            str(SCRIPTS_DIR / "merge_batches.py"),
            "--batch-dir", str(proj_dir / "work" / "batches"),
            "--output", str(merged_path),
        ])
        stale_html = proj_dir / "work" / "stale-reader-note.html"
        run_cmd([
            PYTHON,
            str(SCRIPTS_DIR / "build_html.py"),
            str(merged_path),
            "--output", str(stale_html),
            "--project", str(proj_yaml),
        ])
        stale_audit = subprocess.run(
            [PYTHON, str(SCRIPTS_DIR / "audit.py"), str(proj_yaml), "--html", str(stale_html)],
            text=True,
            capture_output=True,
            check=False,
        )
        if stale_audit.returncode == 0 or "FAIL html.reader_note_subtitle_mismatch" not in stale_audit.stdout:
            raise SystemExit(f"Expected FAIL html.reader_note_subtitle_mismatch on stale reader_notes:\\n{stale_audit.stdout}")

        # 5. Regression gate: v0.3 '成片差异'/'成片未见' badges on a project with no subtitles configured MUST FAIL audit.py!
        nosub_yaml = proj_dir / "project-nosub.yaml"
        nosub_yaml.write_text(
            yaml_text.replace(f"subtitles: {ass_path}", "subtitles: null").replace(
                "subtitles_json: work/subtitles.json", "subtitles_json: null"
            ),
            encoding="utf-8",
        )
        nosub_audit = subprocess.run(
            [PYTHON, str(SCRIPTS_DIR / "audit.py"), str(nosub_yaml), "--html", str(stale_html)],
            text=True,
            capture_output=True,
            check=False,
        )
        if nosub_audit.returncode == 0 or "FAIL html.subtitle_labels_without_subtitles" not in nosub_audit.stdout:
            raise SystemExit(f"Expected FAIL html.subtitle_labels_without_subtitles on v0.3 badges:\\n{nosub_audit.stdout}")

        # 6. Regression gate: finalize_html.py auto-syncs default bootstrap reader_notes.md with subtitle legend + detected terms
        run_cmd([PYTHON, str(SCRIPTS_DIR / "finalize_html.py"), str(proj_yaml), str(merged_path)])
        final_html = (proj_dir / "dist" / "screenplay-study.html").read_text(encoding="utf-8")
        for expected in (
            "对白标识",
            "已参考双语字幕，方便对照对白。",
            "本剧本出现的专业术语",
            "内景 / 外景",
            "画外音",
            "接前",
            "下页续",
            "本场删去",
            "切至",
            "行尾星号（*）",
        ):
            if expected not in final_html:
                raise SystemExit(f"Missing expected synced reader note item {expected!r} in final HTML")
        for unexpected in ("未提供参考字幕", "猛切至", "主观镜头", "银幕字幕卡"):
            if unexpected in final_html:
                raise SystemExit(f"Unexpected term {unexpected!r} appeared in final HTML")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
"""

PDF_HELPER_CODE = """# Synthetic test fixture — contains no copyrighted screenplay or subtitle content.
from __future__ import annotations
from pathlib import Path


def esc(text: str) -> str:
    return text.replace("\\\\", "\\\\\\\\").replace("(", "\\\\(").replace(")", "\\\\)")


def op(text: str, x: float, y: float, size: int = 12) -> str:
    return f"BT 1 0 0 1 {x} {y} Tm /F1 {size} Tf ({esc(text)}) Tj ET\\n"


def write_fixture_inputs(pdf_path: Path, ass_path: Path) -> None:
    pages = [
        [("SYNTHETIC PIER", 230, 560, 16), ("Written by A. TEST", 250, 520)],
        [
            ("2.", 300, 752),
            ("1", 70, 700), ("1", 540, 700),
            ("INT. TIDE STATION - NIGHT", 90, 700),
            ("ELIAS (V.O.)", 250, 660),
            ("MARA (CONT'D)", 250, 630),
            ("Tide gauge holds steady.", 170, 610),
        ],
        [
            ("3.", 300, 752),
            ("2", 70, 700), ("2", 540, 700),
            ("EXT. PIER - DAWN", 90, 700),
            ("Grey light. The flat water looks wrong. *", 90, 672),
            ("MARA", 250, 642),
            ("(lowering her voice)", 210, 633),
            ("We should lock the sluice gate", 170, 618),
            ("before the second bell.", 170, 608),
            ("ELIAS (V.O.)", 250, 576),
            ("The ledger lists four sunken crates, not six.", 170, 558),
            ("MARA (CONT'D)", 250, 526),
            ("Nobody audits a flooded cellar.", 170, 508),
            ("CUT TO:", 440, 476),
            ("3", 70, 430), ("3", 540, 430),
            ("OMITTED", 260, 430),
            ("(MORE)", 250, 110),
        ],
    ]
    objects: list[bytes] = []
    n = len(pages)
    font_id = 3 + n * 2
    p_ids = [3 + i * 2 for i in range(n)]
    c_ids = [4 + i * 2 for i in range(n)]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in p_ids)}] /Count {n} >>".encode("ascii"))
    for i, rows in enumerate(pages):
        stream = "".join(op(*r) for r in rows).encode("latin1")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {c_ids[i]} 0 R >>".encode("ascii")
        )
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\\nstream\\n" + stream + b"endstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

    out = bytearray(b"%PDF-1.4\\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\\n".encode("ascii") + obj + b"\\nendobj\\n")
    xref = len(out)
    out.extend(f"xref\\n0 {len(objects) + 1}\\n0000000000 65535 f \\n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \\n".encode("ascii"))
    out.extend(f"trailer\\n<< /Size {len(objects) + 1} /Root 1 0 R >>\\nstartxref\\n{xref}\\n%%EOF\\n".encode("ascii"))
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(bytes(out))

    ass_path.write_text(
        "[Script Info]\\nTitle: Synthetic\\nScriptType: v4.00+\\n\\n"
        "[Events]\\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\\n"
        "Comment: 0,0:00:02.00,0:00:05.00,Default,,0,0,0,,注：顶部合成注释甲\\n"
        "Dialogue: 0,0:00:12.50,0:00:15.20,Default,,0,0,0,,我们现在就得锁死水闸，赶在第二遍钟声敲响之前。\\\\NWe should lock the sluice gate before the second bell.\\n"
        "Dialogue: 0,0:00:18.00,0:00:21.00,Default,,0,0,0,,账本上写着货船昨晚根本没靠岸。\\\\NThe ledger lists the freighter never docked.\\n",
        encoding="utf-8",
    )
"""


LOCK_HARNESS_CODE = """# Synthetic test fixture — contains no copyrighted screenplay or subtitle content.
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(sys.argv[1])
WORK_ROOT = Path(sys.argv[2])
PYTHON = sys.argv[3]

# A model is passed so the lock is reached without contacting any endpoint.
RUN_ARGS = [
    "--display-page-start", "1",
    "--display-page-end", "1",
    "--model", "synthetic-local-26b",
    "--base-url", "http://127.0.0.1:9/v1",
]


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, capture_output=True, check=False)


def write_lock(lock_path: Path, pid: int) -> None:
    payload = {"pid": pid, "started_at": "2026-01-01T00:00:00+00:00"}
    lock_path.write_text(json.dumps(payload) + "\\n", encoding="utf-8")


def dead_pid() -> int:
    proc = subprocess.Popen([PYTHON, "-c", "pass"])
    proc.wait()
    return proc.pid


def main() -> None:
    proj_dir = WORK_ROOT / "lock-proj"
    init = run_cmd([
        PYTHON, str(SCRIPTS_DIR / "init_project.py"), str(proj_dir),
        "--title", "Synthetic Lock", "--chinese-title", "合成锁",
    ])
    if init.returncode != 0:
        raise SystemExit("init_project failed:\\n" + init.stdout + init.stderr)
    proj_yaml = proj_dir / "project.yaml"
    lock_path = proj_dir / "work" / ".translate.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    translate = [PYTHON, str(SCRIPTS_DIR / "translate_batch.py"), str(proj_yaml)]

    def expect(ok: bool, label: str, res: subprocess.CompletedProcess[str]) -> None:
        if not ok:
            raise SystemExit(f"{label}\\nSTDOUT:\\n{res.stdout}\\nSTDERR:\\n{res.stderr}")

    # A live owner (this process) blocks a run and refuses --unlock.
    write_lock(lock_path, os.getpid())
    blocked = run_cmd(translate + RUN_ARGS)
    expect(
        blocked.returncode != 0
        and "another translation process" in blocked.stderr
        and lock_path.exists(),
        "Expected a live owner to block a run",
        blocked,
    )
    live_unlock = run_cmd(translate + ["--unlock"])
    expect(
        live_unlock.returncode != 0
        and "still running" in live_unlock.stderr
        and lock_path.exists(),
        "Expected --unlock to refuse a live owner",
        live_unlock,
    )

    # A stale owner (process already gone) is named as stale with the --unlock hint.
    write_lock(lock_path, dead_pid())
    stale = run_cmd(translate + RUN_ARGS)
    expect(
        stale.returncode != 0
        and "no longer running" in stale.stderr
        and "--unlock" in stale.stderr
        and lock_path.exists(),
        "Expected a stale lock to block a run with the --unlock hint",
        stale,
    )

    # --unlock clears a stale lock and leaves nothing behind.
    cleared = run_cmd(translate + ["--unlock"])
    expect(
        cleared.returncode == 0 and not lock_path.exists(),
        "Expected --unlock to clear a stale lock",
        cleared,
    )

    # An unreadable lock (e.g. a partial write) is reported and can be cleared too.
    lock_path.write_text("not json", encoding="utf-8")
    unknown = run_cmd(translate + RUN_ARGS)
    expect(
        unknown.returncode != 0
        and "no readable owner" in unknown.stderr
        and "--unlock" in unknown.stderr
        and lock_path.exists(),
        "Expected an unreadable lock to block a run with the --unlock hint",
        unknown,
    )
    cleared_unknown = run_cmd(translate + ["--unlock"])
    expect(
        cleared_unknown.returncode == 0 and not lock_path.exists(),
        "Expected --unlock to clear an unreadable lock",
        cleared_unknown,
    )

    # --unlock with no lock file is a harmless success.
    none = run_cmd(translate + ["--unlock"])
    expect(none.returncode == 0, "Expected --unlock without a lock to succeed", none)


if __name__ == "__main__":
    main()
"""


def build_checks(tmp_dir: Path, python: str) -> list[SmokeCheck]:
    work_root = tmp_dir / "translate-batch-check"
    work_root.mkdir(parents=True, exist_ok=True)
    (work_root / "make_demo_pdf_helper.py").write_text(
        PDF_HELPER_CODE, encoding="utf-8"
    )
    harness = work_root / "run_translate_batch_harness.py"
    harness.write_text(HARNESS_CODE, encoding="utf-8")
    lock_harness = work_root / "run_lock_harness.py"
    lock_harness.write_text(LOCK_HARNESS_CODE, encoding="utf-8")
    return [
        {
            "name": "translate_batch_slim_pipeline",
            "command": [python, str(harness), str(SCRIPTS_DIR), str(work_root), python],
        },
        {
            "name": "translate_batch_lock_guard",
            "command": [
                python,
                str(lock_harness),
                str(SCRIPTS_DIR),
                str(work_root),
                python,
            ],
        },
    ]

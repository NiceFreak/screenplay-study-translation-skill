#!/usr/bin/env python3
"""Build a multi-scene SYNTHETIC screenplay benchmark project for local LLM quality testing.

Synthetic fixture declaration:
All plot elements, characters (ARTHUR VALE, NAIRA CHEN, INSPECTOR BRENN), locations
(GRAY ANCHOR CLOCKTOWER, SLUICE GALLERY), dialogue, and bilingual subtitles in this
file are 100% original synthetic content invented solely for testing translation
tone inheritance, subtitle divergence judgment, and slim-I/O batch execution.
No copyrighted screenplay or subtitle content is used.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


SCRIPTS_DIR = Path(__file__).resolve().parent


def esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def op(text: str, x: float, y: float, size: int = 12) -> str:
    return f"BT 1 0 0 1 {x} {y} Tm /F1 {size} Tf ({esc(text)}) Tj ET\n"


# 7 physical pages: Page 1 = Title Page (display_page 0), Pages 2..7 = display_page 1..6.
# Batch 1 (p001-002): Pre-seeded style anchor ("cloud baseline") establishing restrained maritime-noir prose.
# Batch 2 (p003-004): Dense physical-line-wrapped atmospheric action, wrapped parentheticals,
#                     CHYRON/INSERT markers, revision *, and 3-way subtitle divergence + annotation.
# Batch 3 (p005-006): Rapid multi-speaker subtext confrontation, OMITTED scene, transitions, (MORE), italics/emphasis.
BENCHMARK_PAGES: list[list[tuple[Any, ...]]] = [
    # Physical Page 1 (display_page 0: Title Page)
    [
        ("THE HARBOR CLOCKMAKER", 195, 560, 16),
        ("Written by", 270, 520),
        ("E. K. SYNTHETIC", 252, 500),
        ("Revised Production Draft - Synthetic Benchmark", 170, 140),
    ],
    # Physical Page 2 (display_page 1 - Batch 1 Style Anchor)
    [
        ("2.", 300, 752),
        ("1", 70, 700),
        ("1", 540, 700),
        ("INT. GRAY ANCHOR CLOCKTOWER - LANTERN ROOM - NIGHT", 90, 700),
        ("Fog presses against the curved glass like wet wool. Every", 90, 672),
        ("four seconds, the brass pendulum shears the silence.", 90, 656),
        ("ARTHUR VALE, 50s, oil-stained cuffs rolled neat, holds a", 90, 628),
        ("watchmaker's loupe to his eye.", 90, 612),
        ("ARTHUR", 250, 580),
        ("(without turning)", 210, 562),
        ("You climbed eighty-four steps in soaked boots.", 170, 544),
        ("NAIRA (O.S.)", 250, 512),
        ("Eighty-six. Two at the bottom are under tidewater.", 170, 494),
        ("CUT TO:", 440, 458),
    ],
    # Physical Page 3 (display_page 2 - Batch 1 Style Anchor)
    [
        ("3.", 300, 752),
        ("2", 70, 700),
        ("2", 540, 700),
        ("EXT. BREAKWATER CAUSEWAY - NIGHT", 90, 700),
        ("Black swell licks the granite blocks. A solitary patrol", 90, 672),
        ("launch drifts dark, engine cut.", 90, 656),
        ("ARTHUR (V.O.)", 250, 624),
        ("When the harbor clock stops, nothing clears the narrows.", 170, 606),
        ("ARTHUR (CONT'D)", 250, 574),
        ("Not freighters. Not patrol boats. Not mistakes.", 170, 556),
    ],
    # Physical Page 4 (display_page 3 - Batch 2 Local LLM Target)
    [
        ("4.", 300, 752),
        ("3", 70, 700),
        ("3", 540, 700),
        ("INT. GRAY ANCHOR CLOCKTOWER - GEAR LANDING - NIGHT", 90, 700),
        ('CHYRON: "03:42 A.M. - LOW SLACK"', 90, 674),
        ("Through the salt-crusted louver, a distant searchlight rakes", 90, 646),
        ("across the iron counterweights before dying in the rafters.", 90, 630),
        ("NAIRA CHEN, 30s, rainwater dripping from a canvas satchel,", 90, 602),
        ("sets a corroded TIDE REGULATOR on the workbench. *", 90, 586),
        ("NAIRA", 250, 554),
        ("(unbuckling the leather strap,", 205, 536),
        ("keeping her voice level)", 205, 520),
        ("Harbor Control swore this regulator burned in the", 170, 502),
        ("drydock fire last winter.", 170, 486),
        ("ARTHUR", 250, 454),
        ("Saltwater leaves green verdigris. Fire leaves ash.", 170, 436),
        ("ARTHUR (CONT'D)", 250, 404),
        ("Whoever gave you that pulled it off Wreck Seven tonight.", 170, 386),
    ],
    # Physical Page 5 (display_page 4 - Batch 2 Local LLM Target)
    [
        ("5.", 300, 752),
        ("INSERT SHOT - BRASS TIDE REGULATOR *", 90, 700),
        ("A hairline chisel mark bisects the serial stamp: 1894-B.", 90, 674),
        ("NAIRA", 250, 642),
        ("The manifest lists four ballast crates lost in the channel.", 170, 624),
        ("I counted six floating empty behind the north pilings.", 170, 608),
        ("ARTHUR", 250, 576),
        ("(setting down the loupe)", 210, 558),
        ("Inspector Brenn signed that manifest himself.", 170, 540),
        ("NAIRA", 250, 508),
        ("Then Brenn is buying thirty minutes of dead clock.", 170, 490),
        ("DISSOLVE TO:", 430, 454),
    ],
    # Physical Page 6 (display_page 5 - Batch 3 Local LLM Target)
    [
        ("6.", 300, 752),
        ("4", 70, 700),
        ("4", 540, 700),
        ("INT. SLUICE GALLERY - CONTINUOUS", 90, 700),
        ("Rusted chain hoists hang like meat hooks over black water.", 90, 672),
        ("INSPECTOR BRENN, 60s, trench coat pristine despite the gale,", 90, 656),
        ("checks a silver pocket watch against the wall gauge.", 90, 640),
        ("BRENN", 250, 608),
        ("Give me twenty minutes of silence from that tower.", 170, 590),
        ("ARTHUR (O.S.)", 250, 558),
        ("A tower clock is not a witness you can bribe, Thomas.", 170, 540),
        ("5", 70, 490),
        ("5", 540, 490),
        ("OMITTED", 260, 490),
        ("CUT TO:", 440, 450),
    ],
    # Physical Page 7 (display_page 6 - Batch 3 Local LLM Target)
    [
        ("7.", 300, 752),
        ("6", 70, 700),
        ("6", 540, 700),
        ("EXT. GRAY ANCHOR CLOCKTOWER - CATWALK - PRE-DAWN", 90, 700),
        ("Wind tears spray off the whitecaps. The great minute hand", 90, 672),
        ("shudders -- then LURCHES forward with a metallic CLANG. *", 90, 656),
        ("NAIRA", 250, 624),
        ("They cut the harbor searchlights!", 170, 606),
        ("ARTHUR", 250, 574),
        ("(hand steady on the release lever)", 200, 556),
        ("Let them sail blind. The bell carries three miles.", 170, 538),
        ("(MORE)", 250, 110),
        ("FADE OUT.", 440, 90),
    ],
]

SYNTHETIC_ASS = """[Script Info]
Title: The Harbor Clockmaker (Synthetic Benchmark)
ScriptType: v4.00+

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:03.00,0:00:07.00,Comment,,0,0,0,,{\\an8}注：灰锚钟楼建于1894年，是雾港航道封锁与潮闸启闭的唯一授时基准。
Dialogue: 0,0:00:18.00,0:00:21.50,Default,,0,0,0,,你穿着湿透的靴子爬了八十四级台阶。\\NYou climbed eighty-four steps in soaked boots.
Dialogue: 0,0:00:22.00,0:00:25.50,Default,,0,0,0,,是八十六级。最底下两级已经淹在潮水里了。\\NEighty-six. Two at the bottom are under tidewater.
Dialogue: 0,0:00:38.00,0:00:42.00,Default,,0,0,0,,只要港口的钟一停，什么船都出不了窄水道。\\NWhen the harbor clock stops, nothing clears the narrows.
Dialogue: 0,0:01:05.00,0:01:10.00,Default,,0,0,0,,港务局发誓说这台潮汐校准仪去年冬天就烧毁在干船坞大火里了。\\NHarbor Control swore this regulator burned in the drydock fire last winter.
Dialogue: 0,0:01:11.00,0:01:14.80,Default,,0,0,0,,海水留下的是铜绿，大火留下的是灰烬。\\NSaltwater leaves green verdigris. Fire leaves ash.
Dialogue: 0,0:01:32.00,0:01:37.50,Default,,0,0,0,,舱单上记着四只压舱箱沉在航道里，可昨晚北栈桥根本没有驳船靠岸。\\NThe manifest lists four ballast crates lost in the channel, yet no barge docked last night.
Dialogue: 0,0:01:44.00,0:01:47.50,Default,,0,0,0,,那布伦督察就是在买钟楼停摆的三十分钟。\\NThen Brenn is buying thirty minutes of dead clock.
Dialogue: 0,0:02:10.00,0:02:14.00,Default,,0,0,0,,让那座钟楼给我安静二十分钟。\\NGive me twenty minutes of silence from that tower.
Dialogue: 0,0:02:38.00,0:02:41.00,Default,,0,0,0,,他们把港口的探照灯全掐了！\\NThey cut the harbor searchlights!
Dialogue: 0,0:02:42.00,0:02:46.50,Default,,0,0,0,,由他们摸黑开船吧。钟声能传三英里。\\NLet them sail blind. The bell carries three miles.
"""

BATCH1_GOLD_ANCHOR: dict[str, Any] = {
    "version": 1,
    "batch_id": "translated-p001-002",
    "source_pages": {"start": 1, "end": 2},
    "has_subtitles": True,
    "front_matter": [
        {
            "id": "front-001",
            "type": "note",
            "pdf_page": 1,
            "display_page": 0,
            "source": "THE HARBOR CLOCKMAKER",
            "translation": "片名：__雾港修表人__（原文 THE HARBOR CLOCKMAKER）",
        },
        {
            "id": "front-002",
            "type": "note",
            "pdf_page": 1,
            "display_page": 0,
            "source": "Written by E. K. SYNTHETIC",
            "translation": "编剧：__E·K·辛塞蒂__",
        },
        {
            "id": "front-003",
            "type": "note",
            "pdf_page": 1,
            "display_page": 0,
            "source": "Revised Production Draft - Synthetic Benchmark",
            "translation": "修订制作稿（合成基准测试版）",
        },
    ],
    "entries": [
        {
            "id": "p001-e001",
            "type": "scene_heading",
            "pdf_page": 2,
            "display_page": 1,
            "source": "INT. GRAY ANCHOR CLOCKTOWER - LANTERN ROOM - NIGHT",
            "translation": "内景。__灰锚钟楼__ — 灯室 — 夜",
            "markers": [
                {"type": "scene_no", "text": "1", "scene_no": "1", "position": "left"},
                {"type": "scene_no", "text": "1", "scene_no": "1", "position": "right"},
            ],
        },
        {
            "id": "p001-e002",
            "type": "action",
            "pdf_page": 2,
            "display_page": 1,
            "source": "Fog presses against the curved glass like wet wool. Every",
            "translation": "浓雾像湿透的羊毛般死死贴着弧形玻璃。每隔",
        },
        {
            "id": "p001-e003",
            "type": "action",
            "pdf_page": 2,
            "display_page": 1,
            "source": "four seconds, the brass pendulum shears the silence.",
            "translation": "四秒，黄铜钟摆便利落地劈开一次死寂。",
        },
        {
            "id": "p001-e004",
            "type": "action",
            "pdf_page": 2,
            "display_page": 1,
            "source": "ARTHUR VALE, 50s, oil-stained cuffs rolled neat, holds a",
            "translation": "__阿瑟·维尔__（五十多岁，沾满机油的袖口卷得一丝不苟）把一枚",
        },
        {
            "id": "p001-e005",
            "type": "action",
            "pdf_page": 2,
            "display_page": 1,
            "source": "watchmaker's loupe to his eye.",
            "translation": "修表寸镜抵在眼眶上。",
        },
        {
            "id": "p001-e006",
            "type": "character",
            "pdf_page": 2,
            "display_page": 1,
            "source": "ARTHUR",
            "translation": "__阿瑟__",
        },
        {
            "id": "p001-e007",
            "type": "parenthetical",
            "pdf_page": 2,
            "display_page": 1,
            "source": "(without turning)",
            "translation": "（头也没回）",
        },
        {
            "id": "p001-e008",
            "type": "dialogue",
            "pdf_page": 2,
            "display_page": 1,
            "source": "You climbed eighty-four steps in soaked boots.",
            "translation": "你穿着湿透的靴子爬了八十四级台阶。",
            "subtitle_label": "字幕匹配",
            "subtitle_event_index": 1,
            "subtitle_start": 18.0,
            "subtitle_end": 21.5,
        },
        {
            "id": "p001-e009",
            "type": "character",
            "pdf_page": 2,
            "display_page": 1,
            "source": "NAIRA (O.S.)",
            "translation": "__奈拉__（离画）",
            "markers": [{"type": "voice_or_position", "text": "(O.S.)"}],
        },
        {
            "id": "p001-e010",
            "type": "dialogue",
            "pdf_page": 2,
            "display_page": 1,
            "source": "Eighty-six. Two at the bottom are under tidewater.",
            "translation": "是八十六级。最底下两级已经淹在潮水里了。",
            "subtitle_label": "字幕匹配",
            "subtitle_event_index": 2,
            "subtitle_start": 22.0,
            "subtitle_end": 25.5,
        },
        {
            "id": "p001-e011",
            "type": "transition",
            "pdf_page": 2,
            "display_page": 1,
            "source": "CUT TO:",
            "translation": "切至：",
        },
        {
            "id": "p002-e012",
            "type": "scene_heading",
            "pdf_page": 3,
            "display_page": 2,
            "source": "EXT. BREAKWATER CAUSEWAY - NIGHT",
            "translation": "外景。__防波堤栈道__ — 夜",
            "markers": [
                {"type": "scene_no", "text": "2", "scene_no": "2", "position": "left"},
                {"type": "scene_no", "text": "2", "scene_no": "2", "position": "right"},
            ],
        },
        {
            "id": "p002-e013",
            "type": "action",
            "pdf_page": 3,
            "display_page": 2,
            "source": "Black swell licks the granite blocks. A solitary patrol",
            "translation": "漆黑的涌浪舔舐着花岗岩砌块。一艘孤零零的巡逻艇",
        },
        {
            "id": "p002-e014",
            "type": "action",
            "pdf_page": 3,
            "display_page": 2,
            "source": "launch drifts dark, engine cut.",
            "translation": "熄了引擎，在暗处静静漂流。",
        },
        {
            "id": "p002-e015",
            "type": "character",
            "pdf_page": 3,
            "display_page": 2,
            "source": "ARTHUR (V.O.)",
            "translation": "__阿瑟__（画外音）",
            "markers": [{"type": "voice_or_position", "text": "(V.O.)"}],
        },
        {
            "id": "p002-e016",
            "type": "dialogue",
            "pdf_page": 3,
            "display_page": 2,
            "source": "When the harbor clock stops, nothing clears the narrows.",
            "translation": "只要港口的钟一停，什么船都出不了窄水道。",
            "subtitle_label": "字幕匹配",
            "subtitle_event_index": 3,
            "subtitle_start": 38.0,
            "subtitle_end": 42.0,
        },
        {
            "id": "p002-e017",
            "type": "character",
            "pdf_page": 3,
            "display_page": 2,
            "source": "ARTHUR (CONT'D)",
            "translation": "__阿瑟__（接前）",
            "markers": [{"type": "contd", "text": "(CONT'D)"}],
        },
        {
            "id": "p002-e018",
            "type": "dialogue",
            "pdf_page": 3,
            "display_page": 2,
            "source": "Not freighters. Not patrol boats. Not mistakes.",
            "translation": "货轮出不去，巡逻艇出不去，见不得光的差错也出不去。",
            "subtitle_label": "字幕未见",
        },
    ],
}

PROJECT_TERMINOLOGY = """# Project Terminology (Synthetic Benchmark)

| English | Chinese | Notes |
|---------|---------|-------|
| ARTHUR VALE | 阿瑟·维尔 | 老修表匠，男主 |
| ARTHUR | 阿瑟 | 阿瑟·维尔简称 |
| NAIRA CHEN | 奈拉·陈 | 港务调查员，女主 |
| NAIRA | 奈拉 | 奈拉·陈简称 |
| INSPECTOR BRENN | 布伦督察 | 港务督察 Thomas Brenn |
| BRENN | 布伦 | 布伦督察简称 |
| THOMAS | 托马斯 | 布伦督察教名 |
| GRAY ANCHOR CLOCKTOWER | 灰锚钟楼 | 1894年建的港口授时钟楼 |
| SLUICE GALLERY | 潮闸廊道 | 钟楼下方的水闸机械廊道 |
| TIDE REGULATOR | 潮汐校准仪 | 控制钟摆与潮汐同步的黄铜核心部件 |
| HARBOR CONTROL | 港务局 | 港口管制中心 |
| WRECK SEVEN | 七号沉船 | 航道外侧禁航沉船点 |
"""


def build_pdf_bytes(pages: list[list[tuple[Any, ...]]]) -> bytes:
    objects: list[bytes] = []
    n = len(pages)
    font_id = 3 + n * 2
    p_ids = [3 + i * 2 for i in range(n)]
    c_ids = [4 + i * 2 for i in range(n)]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(
        f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in p_ids)}] /Count {n} >>".encode(
            "ascii"
        )
    )
    for i, rows in enumerate(pages):
        stream = "".join(op(*r) for r in rows).encode("latin1")
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                f"/Contents {c_ids[i]} 0 R >>"
            ).encode("ascii")
        )
        objects.append(
            b"<< /Length "
            + str(len(stream)).encode("ascii")
            + b" >>\nstream\n"
            + stream
            + b"endstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


def run_step(cmd: list[str]) -> None:
    res = subprocess.run(cmd, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Step failed: {' '.join(cmd)}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a 6-display-page synthetic screenplay project for local LLM benchmarking."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("work/synthetic-harbor-clock"),
        help="Destination directory for the generated benchmark project (default: work/synthetic-harbor-clock).",
    )
    parser.add_argument(
        "--no-seed-batch1",
        action="store_true",
        help="Do not pre-seed Batch 1 (p001-002) gold style anchor; let the model translate from page 1.",
    )
    args = parser.parse_args()

    proj_dir = args.out_dir.expanduser().resolve()
    python = sys.executable

    run_step(
        [
            python,
            str(SCRIPTS_DIR / "init_project.py"),
            str(proj_dir),
            "--title",
            "The Harbor Clockmaker",
            "--chinese-title",
            "雾港修表人",
            "--force",
        ]
    )

    pdf_path = proj_dir / "inputs" / "screenplay.pdf"
    ass_path = proj_dir / "inputs" / "subtitles.ass"
    pdf_path.write_bytes(build_pdf_bytes(BENCHMARK_PAGES))
    ass_path.write_text(SYNTHETIC_ASS, encoding="utf-8")

    proj_yaml = proj_dir / "project.yaml"
    yaml_text = proj_yaml.read_text(encoding="utf-8")
    yaml_text = yaml_text.replace("subtitles: null", "subtitles: inputs/subtitles.ass")
    yaml_text = yaml_text.replace(
        "displayed_page_offset: 0", "displayed_page_offset: -1"
    )
    yaml_text += "\n# Synthetic benchmark context: Revised Production Draft\n"
    proj_yaml.write_text(yaml_text, encoding="utf-8")

    (proj_dir / "references" / "terminology.md").write_text(
        PROJECT_TERMINOLOGY, encoding="utf-8"
    )
    (proj_dir / "references" / "front_matter.md").write_text(
        "# 封面信息\n\n- 片名：雾港修表人（THE HARBOR CLOCKMAKER）\n- 编剧：E·K·辛塞蒂\n- 版本：修订制作稿（合成基准测试版）\n",
        encoding="utf-8",
    )

    run_step([python, str(SCRIPTS_DIR / "extract_pdf.py"), str(proj_yaml)])
    run_step(
        [
            python,
            str(SCRIPTS_DIR / "parse_subtitles.py"),
            str(ass_path),
            "--output",
            str(proj_dir / "work" / "subtitles.json"),
        ]
    )
    run_step([python, str(SCRIPTS_DIR / "scan_markers.py"), str(proj_yaml)])
    run_step([python, str(SCRIPTS_DIR / "validate_sample.py"), str(proj_yaml)])
    run_step([python, str(SCRIPTS_DIR / "confirm_stage2.py"), str(proj_yaml)])
    run_step(
        [
            python,
            str(SCRIPTS_DIR / "build_style_profile.py"),
            str(proj_dir / "work" / "source-lines.json"),
            "--output",
            str(proj_dir / "work" / "style-profile.json"),
        ]
    )

    for start, end in ((1, 2), (3, 4), (5, 6)):
        run_step(
            [
                python,
                str(SCRIPTS_DIR / "package_batch_context.py"),
                str(proj_yaml),
                "--display-page-start",
                str(start),
                "--display-page-end",
                str(end),
            ]
        )

    if not args.no_seed_batch1:
        b1_path = proj_dir / "work" / "batches" / "translated-p001-002.json"
        b1_path.parent.mkdir(parents=True, exist_ok=True)
        b1_path.write_text(
            json.dumps(BATCH1_GOLD_ANCHOR, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        run_step(
            [python, str(SCRIPTS_DIR / "validate_batch.py"), str(b1_path), "--final"]
        )
        print(f"INFO seeded_style_anchor {b1_path}")

    run_step([python, str(SCRIPTS_DIR / "sync_reader_notes.py"), str(proj_yaml)])
    print(f"INFO benchmark_ready {proj_yaml}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

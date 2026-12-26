#!/usr/bin/env python3
"""Deterministically sync project-local references/reader_notes.md from Stage 2+ artifacts.

Aligns the subtitle divergence legend with actual project subtitle configuration
and populates `## 本剧本出现的专业术语` with only the screenplay format conventions
and markers actually detected in the current screenplay (`source-lines.json`,
`source-markers.json`, and any translated batches). Zero LLM token cost.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import audit
import init_project


INT_EXT_RE = re.compile(r"^(?:INT\./EXT\.|EXT\./INT\.|INT/EXT\.?|I/E\.?)\s+")
INT_RE = re.compile(r"^INT\.\s+")
EXT_RE = re.compile(r"^EXT\.\s+")
SCENE_CONTINUOUS_RE = re.compile(r"^(?:INT|EXT|I/E)\b.*\bCONTINUOUS\b")
VO_RE = re.compile(r"\(\s*V\.?O\.?(?:\s*/[^)]*)?\)")
OS_RE = re.compile(r"\(\s*O\.?S\.?(?:\s*/[^)]*)?\)")
OC_RE = re.compile(r"\(\s*O\.?C\.?(?:\s*/[^)]*)?\)")
CONTD_RE = re.compile(r"\(\s*CONT(?:'D|INUED)\s*\)|^CONTINUED:?$")
MORE_RE = re.compile(r"^\(?MORE\)?$")
OMITTED_RE = re.compile(r"^(?:\d+[A-Z]?\s+)?OMM?ITTED(?:\s+\d+[A-Z]?)?$")
CHYRON_RE = re.compile(r"^CHYRON\b")
SUPER_RE = re.compile(r"^SUPER(?:IMPOSE)?\s*:")
TITLE_CARD_RE = re.compile(
    r"^(?:TITLE\s+ON\s+SCREEN|TITLE\s+CARD|MAIN\s+TITLES?|ON\s+SCREEN\s*:)"
)
INSERT_RE = re.compile(r"^INSERT(?:\s+SHOT|\s*[-:—])")
POV_RE = re.compile(r"^(?:[A-Z0-9' .-]+\s+)?P\.?O\.?V\.?\b")
MONTAGE_RE = re.compile(r"^(?:BEGIN\s+)?(?:MONTAGE|SERIES\s+OF\s+SHOTS)\b")
INTERCUT_RE = re.compile(r"^INTERCUT\b")
CUT_TO_RE = re.compile(r"^(?:HARD\s+)?CUT\s+TO:?$")
SMASH_CUT_RE = re.compile(r"^SMASH\s+CUT(?:\s+TO)?:?$")
MATCH_CUT_RE = re.compile(r"^MATCH\s+CUT(?:\s+TO)?:?$")
JUMP_CUT_RE = re.compile(r"^JUMP\s+CUT(?:\s+TO)?:?$")
DISSOLVE_TO_RE = re.compile(r"^DISSOLVE\s+TO:?$")
FADE_IN_RE = re.compile(r"^FADE\s+IN:?$")
FADE_OUT_RE = re.compile(r"^FADE\s+(?:OUT|TO\s+BLACK)[.:]?$")
BACK_TO_RE = re.compile(r"^BACK\s+TO(?:\s+SCENE|\s+PRESENT)?:?$")
TRAILING_REV_STAR_RE = re.compile(r"\S\s+\*$")


def is_all_caps_line(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    return bool(letters) and all(ch.isupper() for ch in letters)


def is_default_init_template(text: str) -> bool:
    stripped = text.strip()
    return stripped in {
        init_project.reader_notes_markdown(True).strip(),
        init_project.reader_notes_markdown(False).strip(),
    }


def load_json_if_exists(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def load_translated_batches(project_dir: Path) -> list[dict[str, Any]]:
    batch_dir = project_dir / "work" / "batches"
    if not batch_dir.exists():
        return []
    batches: list[dict[str, Any]] = []
    for path in sorted(batch_dir.glob("translated-*.json")):
        payload = load_json_if_exists(path)
        if payload is not None:
            batches.append(payload)
    return batches


def detect_has_subtitles(
    project_file: Path,
    config: dict[str, Any],
    batches: list[dict[str, Any]],
) -> bool:
    inputs = audit.section(config, "inputs")
    outputs = audit.section(config, "outputs")
    if inputs.get("subtitles") not in {None, ""}:
        return True
    subtitles_json = audit.resolve_path(project_file, outputs.get("subtitles_json"))
    if subtitles_json is not None and subtitles_json.exists():
        return True
    return any(bool(batch.get("has_subtitles")) for batch in batches)


def collect_body_lines(
    source_lines_payload: dict[str, Any] | None,
    batches: list[dict[str, Any]],
) -> list[str]:
    lines: list[str] = []
    if source_lines_payload is not None:
        raw_rows = source_lines_payload.get("rows")
        if isinstance(raw_rows, list):
            has_positive_display = any(
                isinstance(r, dict)
                and isinstance(r.get("display_page"), int)
                and r["display_page"] >= 1
                for r in raw_rows
            )
            for row in raw_rows:
                if not isinstance(row, dict):
                    continue
                if row.get("zone", "body") != "body":
                    continue
                dp = row.get("display_page")
                if has_positive_display and isinstance(dp, int) and dp < 1:
                    continue
                text = str(row.get("text") or "").strip()
                if text:
                    lines.append(text)
    for batch in batches:
        entries = batch.get("entries")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            dp = entry.get("display_page")
            if isinstance(dp, int) and dp < 1:
                continue
            src = str(entry.get("source") or "").strip()
            if src:
                lines.append(src)
    return lines


def detect_translation_preferences(batches: list[dict[str, Any]]) -> dict[str, str]:
    prefs: dict[str, str] = {}
    for batch in batches:
        entries = batch.get("entries")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            src = str(entry.get("source") or "")
            zh = str(entry.get("translation") or "")
            if "vo" not in prefs and VO_RE.search(src):
                if "画外音" in zh:
                    prefs["vo"] = "画外音"
                elif "旁白" in zh:
                    prefs["vo"] = "旁白"
            if "contd" not in prefs and CONTD_RE.search(src):
                if "接前" in zh:
                    prefs["contd"] = "接前"
                elif "续" in zh:
                    prefs["contd"] = "续"
            if "continuous" not in prefs and SCENE_CONTINUOUS_RE.search(src):
                if "紧接上场" in zh:
                    prefs["continuous"] = "紧接上场"
                elif "连续" in zh:
                    prefs["continuous"] = "连续"
    return prefs


def detect_professional_terms(
    lines: list[str],
    marker_payload: dict[str, Any] | None,
    batches: list[dict[str, Any]],
) -> list[str]:
    marker_types: set[str] = set()
    marker_texts: list[str] = []
    if marker_payload is not None:
        for key in ("known_markers", "markers"):
            records = marker_payload.get(key)
            if not isinstance(records, list):
                continue
            for rec in records:
                if not isinstance(rec, dict):
                    continue
                mtype = str(rec.get("type") or "").strip()
                if mtype:
                    marker_types.add(mtype)
                mtext = str(rec.get("text") or "").strip()
                if mtext:
                    marker_texts.append(mtext)

    has_int = any(INT_RE.search(line) for line in lines)
    has_ext = any(EXT_RE.search(line) for line in lines)
    has_int_ext = any(INT_EXT_RE.search(line) for line in lines)
    has_continuous = any(SCENE_CONTINUOUS_RE.search(line) for line in lines)

    all_signal_texts = [*lines, *marker_texts]
    has_vo = any(VO_RE.search(t) for t in all_signal_texts)
    has_os = any(OS_RE.search(t) for t in all_signal_texts)
    has_oc = any(OC_RE.search(t) for t in all_signal_texts)
    has_contd = ("contd" in marker_types) or any(
        CONTD_RE.search(t) for t in all_signal_texts
    )
    has_more = ("more" in marker_types) or any(
        MORE_RE.fullmatch(line) for line in lines
    )
    has_omitted = ("omitted" in marker_types) or any(
        OMITTED_RE.fullmatch(line) for line in lines
    )

    caps_lines = [line for line in lines if is_all_caps_line(line)]
    has_chyron = any(CHYRON_RE.search(line) for line in lines)
    has_super = any(SUPER_RE.search(line) for line in lines)
    has_title_card = any(TITLE_CARD_RE.search(line) for line in caps_lines)
    has_insert = any(INSERT_RE.search(line) for line in caps_lines)
    has_pov = any(POV_RE.search(line) for line in caps_lines)
    has_montage = any(MONTAGE_RE.search(line) for line in caps_lines)
    has_intercut = any(INTERCUT_RE.search(line) for line in caps_lines)

    has_cut_to = any(CUT_TO_RE.fullmatch(line) for line in caps_lines)
    has_smash_cut = any(SMASH_CUT_RE.fullmatch(line) for line in caps_lines)
    has_match_cut = any(MATCH_CUT_RE.fullmatch(line) for line in caps_lines)
    has_jump_cut = any(JUMP_CUT_RE.fullmatch(line) for line in caps_lines)
    has_dissolve_to = any(DISSOLVE_TO_RE.fullmatch(line) for line in caps_lines)
    has_fade_in = any(FADE_IN_RE.fullmatch(line) for line in caps_lines)
    has_fade_out = any(FADE_OUT_RE.fullmatch(line) for line in caps_lines)
    has_back_to = any(BACK_TO_RE.fullmatch(line) for line in caps_lines)

    has_rev_star = any(TRAILING_REV_STAR_RE.search(line) for line in lines) or any(
        "[[*]]" in str(entry.get("translation") or "")
        for batch in batches
        for entry in (batch.get("entries") or [])
        if isinstance(entry, dict)
    )

    prefs = detect_translation_preferences(batches)
    bullets: list[str] = []

    if has_int or has_ext or has_int_ext:
        zh_parts: list[str] = []
        en_parts: list[str] = []
        if has_int:
            zh_parts.append("内景")
            en_parts.append("INT.")
        if has_ext:
            zh_parts.append("外景")
            en_parts.append("EXT.")
        if has_int_ext:
            zh_parts.append("内/外景")
            en_parts.append("INT./EXT.")
        cont_label = prefs.get("continuous", "连续 / 紧接上场")
        tail = (
            f"（其中 *CONTINUOUS* 译作「{cont_label}」，表示时空不间断接续上一场）。"
            if has_continuous
            else "（如日、夜、黎明等）。"
        )
        bullets.append(
            f"- **{' / '.join(zh_parts)}**（*{' / '.join(en_parts)}*）：场景标题前缀，标示室内或室外空间，后接地点与时间{tail}"
        )

    if has_vo:
        vo_label = prefs.get("vo", "画外音 / 旁白")
        bullets.append(
            f"- **{vo_label}**（*V.O.*, Voice-Over）：说话者不在当前画面场景空间内的叙述、内心独白或远程声音。"
        )
    if has_os:
        bullets.append(
            "- **离画**（*O.S.*, Off-Screen）：说话者身处当前场景物理空间内，但位于银幕画框之外。"
        )
    if has_oc:
        bullets.append(
            "- **离镜**（*O.C.*, Off-Camera）：说话者处于摄影机取景框外，用法接近离画。"
        )

    if has_contd:
        contd_label = prefs.get("contd", "续 / 接前")
        bullets.append(
            f"- **{contd_label}**（*CONT'D*）：同一角色被动作描述打断或跨页后继续说话。"
        )
    if has_more:
        bullets.append(
            "- **下页续**（*MORE*）：原剧本页尾标记，提示当前角色的对白在下一页继续。"
        )
    if has_omitted:
        bullets.append(
            "- **本场删去**（*OMITTED*）：制作稿删场标记；拍摄定稿期删去该场但保留原场号占位，以免后续场号整体顺延。"
        )

    if has_chyron:
        bullets.append(
            "- **银幕字幕卡**（*CHYRON*）：成片画面上叠印的时间、地点或背景说明文字。"
        )
    if has_super:
        bullets.append("- **叠印字幕**（*SUPER*）：成片画面上直接叠印显示的文字信息。")
    if has_title_card:
        bullets.append(
            "- **屏幕字幕**（*TITLE / ON SCREEN*）：银幕上显式打出的标题或说明字卡。"
        )
    if has_insert:
        bullets.append(
            "- **插入镜头**（*INSERT SHOT*）：特写插入拍摄某件器物、书面细节或局部动作的镜头提示。"
        )
    if has_pov:
        bullets.append(
            "- **主观镜头**（*POV*, Point of View）：模拟剧中角色视线所见的镜头视角。"
        )
    if has_montage:
        bullets.append(
            "- **蒙太奇 / 镜头组**（*MONTAGE / SERIES OF SHOTS*）：以一组短镜头快速推进时间、工序或平行事件。"
        )
    if has_intercut:
        bullets.append(
            "- **交叉剪辑**（*INTERCUT*）：在两处或多处空间（如通话双方、双线行动）之间交替切镜。"
        )

    if has_cut_to:
        bullets.append(
            "- **切至**（*CUT TO:*）：硬切转场，不经淡入淡出直接切换至下一场；剧本中通常仅在强调剪辑顿挫与节奏落点时显式写出。"
        )
    if has_smash_cut:
        bullets.append(
            "- **猛切至**（*SMASH CUT TO:*）：骤然硬切，常用于动静或情绪形成强烈反差的转场处。"
        )
    if has_match_cut:
        bullets.append(
            "- **匹配剪接至**（*MATCH CUT TO:*）：利用前后画面在构图、动作或意象上的相似性完成转场。"
        )
    if has_jump_cut:
        bullets.append(
            "- **跳切至**（*JUMP CUT TO:*）：同一视角或连续动作中抽去中间过程，制造时间压缩或紧迫感。"
        )
    if has_dissolve_to:
        bullets.append(
            "- **叠化至**（*DISSOLVE TO:*）：前一画面渐隐的同时后一画面渐显，常提示时间流逝或空间柔和过渡。"
        )
    if has_fade_in and has_fade_out:
        bullets.append(
            "- **淡入 / 淡出**（*FADE IN / FADE OUT*）：画面自黑场渐亮开篇，或渐暗收束至黑场。"
        )
    elif has_fade_in:
        bullets.append(
            "- **淡入**（*FADE IN:*）：画面自黑场渐亮显影，常用于全片或章节开篇。"
        )
    elif has_fade_out:
        bullets.append(
            "- **淡出**（*FADE OUT.*）：画面渐暗收束至黑场，常标示全片或主要段落落幕。"
        )
    if has_back_to:
        bullets.append(
            "- **回到**（*BACK TO:*）：由插入镜头、闪回或支线画面切回主场景。"
        )

    if has_rev_star:
        # Avoid pairing single * italic markup on this line so `（*）` renders literally.
        bullets.append(
            "- **行尾星号（*）**：修订稿标记，表示该行在拍摄定稿或修订轮次中有过改动；译文在行尾原位保留星号，不混入剧情正文。"
        )

    return bullets


def build_synced_reader_notes(project_file: Path) -> tuple[str, int, bool]:
    config = audit.load_simple_yaml(project_file)
    outputs = audit.section(config, "outputs")
    project_dir = project_file.parent

    batches = load_translated_batches(project_dir)
    has_subtitles = detect_has_subtitles(project_file, config, batches)

    source_lines_path = audit.resolve_path(
        project_file, outputs.get("source_lines") or "work/source-lines.json"
    )
    marker_path = audit.resolve_path(
        project_file, outputs.get("marker_inventory") or "work/source-markers.json"
    )
    source_lines_payload = load_json_if_exists(source_lines_path)
    marker_payload = load_json_if_exists(marker_path)

    body_lines = collect_body_lines(source_lines_payload, batches)
    term_bullets = detect_professional_terms(body_lines, marker_payload, batches)

    base_markdown = init_project.reader_notes_markdown(has_subtitles).rstrip()
    if term_bullets:
        full_markdown = (
            base_markdown
            + "\n\n## 本剧本出现的专业术语\n\n"
            + "\n".join(term_bullets)
            + "\n"
        )
    else:
        full_markdown = base_markdown + "\n"
    return full_markdown, len(term_bullets), has_subtitles


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync project-local references/reader_notes.md with subtitle config and detected screenplay terms."
    )
    parser.add_argument("project", type=Path, help="Path to project.yaml.")
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional override path (defaults to <project_dir>/references/reader_notes.md).",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Only update when references/reader_notes.md exists and is still the unedited init_project template.",
    )
    args = parser.parse_args()

    project_file = args.project.expanduser().resolve()
    target = (
        args.output.expanduser().resolve()
        if args.output is not None
        else project_file.parent / "references" / "reader_notes.md"
    )

    if args.auto:
        if not target.exists():
            print(f"INFO reader_notes.auto_skip_missing {target}")
            return 0
        existing = target.read_text(encoding="utf-8")
        if not is_default_init_template(existing):
            print(f"INFO reader_notes.keep_custom {target}")
            return 0

    markdown, term_count, has_subtitles = build_synced_reader_notes(project_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markdown, encoding="utf-8")
    print(
        f"INFO reader_notes.synced {target} has_subtitles={str(has_subtitles).lower()} terms={term_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

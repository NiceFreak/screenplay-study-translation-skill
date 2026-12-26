#!/usr/bin/env python3
"""Deterministic prefill, slim LLM payload packing, and formal batch reconstruction."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import validate_batch


CHARACTER_SUFFIX_RE = re.compile(
    r"^(?P<name>.+?)\s*(?P<tags>(?:\((?:CONT['’]D|V\.O\.|O\.S\.|O\.C\.|MORE)\)\s*)+)(?P<rev>\*\s*)?$",
    re.I,
)
TAG_TOKEN_RE = re.compile(r"\((CONT['’]D|V\.O\.|O\.S\.|O\.C\.|MORE)\)", re.I)
LEADING_LABEL_RE = re.compile(
    r"^\s*(?:\[(?:字幕匹配|字幕差异|字幕未见)\]|【(?:字幕匹配|字幕差异|字幕未见)】|(?:字幕匹配|字幕差异|字幕未见)\s*[:：\-—])\s*"
)
PURE_TRANSITIONS: dict[str, str] = {
    "CUT TO:": "切至：",
    "CUT TO": "切至",
    "FADE IN:": "淡入：",
    "FADE IN.": "淡入。",
    "FADE IN": "淡入",
    "FADE OUT.": "淡出。",
    "FADE OUT:": "淡出：",
    "FADE OUT": "淡出",
    "DISSOLVE TO:": "叠化至：",
    "DISSOLVE TO": "叠化至",
    "SMASH CUT TO:": "猛切至：",
    "SMASH CUT:": "猛切至：",
    "MATCH CUT TO:": "匹配剪接至：",
    "MATCH CUT:": "匹配剪接至：",
    "JUMP CUT TO:": "跳切至：",
    "JUMP CUT:": "跳切至：",
    "BACK TO:": "回到：",
}
DEFAULT_TAG_MAP: dict[str, str] = {
    "CONT'D": "（续）",
    "V.O.": "（旁白）",
    "O.S.": "（离画）",
    "O.C.": "（离镜）",
    "MORE": "（下页续）",
}


def strip_revision_star(text: str) -> tuple[str, bool]:
    has_star = validate_batch.has_source_revision_asterisk(text)
    if not has_star:
        return text.strip(), False
    cleaned = re.sub(r"(?:^|(?<=\s))\*(?!\*)\s*$", "", text).strip()
    return cleaned, True


def append_revision_star(zh: str, has_star: bool) -> str:
    text = zh.strip()
    if not has_star:
        return text
    cleaned = re.sub(r"\s*\[\[\*\]\]\s*", "", text).strip()
    return f"{cleaned} [[*]]"


def extract_style_anchor(
    project_file: Path, current_start: int, max_examples: int = 6
) -> dict[str, Any]:
    """Load non-dialogue style exemplars and tag conventions from approved Batch 1."""
    batch_dir = project_file.parent / "work" / "batches"
    if current_start <= 1 or not batch_dir.exists():
        return {"examples": [], "tag_conventions": {}}
    first_batches = sorted(batch_dir.glob("translated-p001*.json"))
    if not first_batches:
        return {"examples": [], "tag_conventions": {}}
    try:
        payload = json.loads(first_batches[0].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"examples": [], "tag_conventions": {}}
    entries = payload.get("entries")
    if not isinstance(entries, list):
        return {"examples": [], "tag_conventions": {}}

    examples: list[dict[str, str]] = []
    tag_conventions: dict[str, str] = {}
    wanted_types = {"scene_heading", "action", "parenthetical"}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        src = str(entry.get("source") or "").strip()
        zh = str(entry.get("translation") or "").strip()
        etype = str(entry.get("type") or "")
        if not src or not zh:
            continue
        if "(V.O.)" in src.upper() and "（画外音）" in zh:
            tag_conventions["V.O."] = "（画外音）"
        if "(CONT'D)" in src.upper().replace("’", "'") and "（接前）" in zh:
            tag_conventions["CONT'D"] = "（接前）"
        if etype in wanted_types and len(examples) < max_examples:
            examples.append({"type": etype, "src": src, "zh": zh})
    return {"examples": examples, "tag_conventions": tag_conventions}


def lookup_term_case_insensitive(name: str, terms: dict[str, str]) -> str | None:
    target = name.strip().lower()
    for eng, zh in terms.items():
        if eng.strip().lower() == target:
            return zh.strip()
    return None


def wrap_proper_name(zh_name: str) -> str:
    stripped = zh_name.strip()
    if stripped.startswith("__") and stripped.endswith("__"):
        return stripped
    return f"__{stripped}__"


def try_prefill_entry(
    entry: dict[str, Any],
    terms: dict[str, str],
    tag_conventions: dict[str, str] | None = None,
) -> str | None:
    """Deterministically translate unambiguous format markers, transitions, and known speakers."""
    raw_source = str(entry.get("source") or "").strip()
    if not raw_source:
        return None
    etype = str(entry.get("type") or "")
    cleaned, has_star = strip_revision_star(raw_source)
    upper = cleaned.upper().replace("’", "'")
    tag_map = {**DEFAULT_TAG_MAP, **(tag_conventions or {})}

    if etype in {"transition", "format_marker"} and upper in PURE_TRANSITIONS:
        return append_revision_star(PURE_TRANSITIONS[upper], has_star)

    if upper in {
        "(MORE)",
        "MORE",
        "STRUCTURE MARKER: (MORE)",
        "STRUCTURE MARKER: MORE",
    }:
        return append_revision_star(tag_map["MORE"], has_star)

    markers = entry.get("markers") or []
    has_omitted_marker = any(
        isinstance(m, dict) and m.get("type") == "omitted" for m in markers
    )
    if upper == "OMITTED" or (
        has_omitted_marker and upper.startswith("STRUCTURE MARKER:")
    ):
        return append_revision_star("本场删去", has_star)

    if etype == "character":
        direct_zh = lookup_term_case_insensitive(cleaned, terms)
        if direct_zh and "/" not in direct_zh:
            return append_revision_star(wrap_proper_name(direct_zh), has_star)
        match = CHARACTER_SUFFIX_RE.match(raw_source)
        if match:
            base_name = match.group("name").strip()
            base_zh = lookup_term_case_insensitive(base_name, terms)
            if base_zh and "/" not in base_zh:
                tags_raw = match.group("tags")
                rendered_tags = []
                for token in TAG_TOKEN_RE.findall(tags_raw):
                    key = token.upper().replace("’", "'")
                    rendered_tags.append(tag_map.get(key, f"（{key}）"))
                combined = f"{wrap_proper_name(base_zh)}{''.join(rendered_tags)}"
                return append_revision_star(
                    combined, has_star or bool(match.group("rev"))
                )
    return None


def build_unit_candidate_map(
    package: dict[str, Any],
) -> tuple[dict[str, str], dict[str, list[dict[str, Any]]], dict[str, list[str]]]:
    """Map dialogue entry_id -> unit_id, unit_id -> candidates, unit_id -> entry_ids."""
    entry_to_unit: dict[str, str] = {}
    unit_cands: dict[str, list[dict[str, Any]]] = {}
    unit_entries: dict[str, list[str]] = {}
    sub_block = package.get("subtitle_candidates") or {}
    matches = sub_block.get("advisory_matches") or []
    locked_events: set[int] = set()
    for match in matches:
        if not isinstance(match, dict):
            continue
        for cand in match.get("candidates") or []:
            if (
                isinstance(cand, dict)
                and float(cand.get("score") or 0.0) >= 0.95
                and isinstance(cand.get("event_index"), int)
            ):
                locked_events.add(int(cand["event_index"]))

    for idx, match in enumerate(matches, start=1):
        if not isinstance(match, dict):
            continue
        eids = [
            str(eid) for eid in (match.get("entry_ids") or []) if isinstance(eid, str)
        ]
        if not eids:
            continue
        uid = f"u{idx:02d}"
        unit_entries[uid] = eids
        for eid in eids:
            entry_to_unit[eid] = uid
        cands = match.get("candidates") or []
        slim_cands = []
        for cand in cands:
            if not isinstance(cand, dict):
                continue
            ev_idx = cand.get("event_index")
            score = float(cand.get("score") or 0.0)
            if isinstance(ev_idx, int) and ev_idx in locked_events and score < 0.85:
                continue
            ev = cand.get("event") or {}
            slim_cands.append(
                {
                    "event_index": ev_idx,
                    "conf": cand.get("match_confidence"),
                    "text": ev.get("text"),
                }
            )
        if slim_cands:
            unit_cands[uid] = slim_cands
    return entry_to_unit, unit_cands, unit_entries


def load_subtitle_annotations_for_project(
    project_file: Path, current_start: int
) -> list[str]:
    sub_path = project_file.parent / "work" / "subtitles.json"
    if not sub_path.exists():
        return []
    all_notes = validate_batch.load_subtitle_annotations(sub_path)
    if not all_notes:
        return []
    batch_dir = project_file.parent / "work" / "batches"
    prior_text = ""
    if batch_dir.exists():
        chunks: list[str] = []
        for path in sorted(batch_dir.glob("translated-p*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            pages = payload.get("source_pages") or {}
            if int(pages.get("end") or 0) < current_start:
                chunks.append(
                    validate_batch.normalize_text(
                        json.dumps(payload, ensure_ascii=False)
                    )
                )
        prior_text = "\n".join(chunks)
    return [
        note
        for note in all_notes
        if validate_batch.normalize_text(note) not in prior_text
    ]


def build_slim_payload(
    project_file: Path,
    draft: dict[str, Any],
    package: dict[str, Any],
    project_terms: dict[str, str],
) -> tuple[dict[str, Any], dict[str, str], dict[str, list[str]]]:
    """Build compact prompt payload, returning (payload, prefilled_map, unit_entries)."""
    pages = draft.get("source_pages") or {}
    start_page = int(pages.get("start") or 1)
    anchor = extract_style_anchor(project_file, start_page)
    tag_conventions = anchor.get("tag_conventions") or {}

    merged_terms: dict[str, str] = {}
    for row in (package.get("terminology") or {}).get("relevant_terms") or []:
        if isinstance(row, dict) and row.get("english") and row.get("chinese"):
            merged_terms[str(row["english"])] = str(row["chinese"])
    for eng, zh in project_terms.items():
        merged_terms.setdefault(eng, zh)

    entry_to_unit, unit_cands, unit_entries = build_unit_candidate_map(package)
    has_subtitles = bool(draft.get("has_subtitles", False))
    prefilled_map: dict[str, str] = {}
    emitted_cand_units: set[str] = set()
    flow: list[dict[str, Any]] = []

    for entry in draft.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        eid = str(entry.get("id") or "")
        etype = str(entry.get("type") or "")
        src = str(entry.get("source") or "")
        prefill = try_prefill_entry(entry, merged_terms, tag_conventions)
        if prefill is not None:
            prefilled_map[eid] = prefill
            flow.append({"id": eid, "t": etype, "src": src, "pre": prefill})
            continue
        item: dict[str, Any] = {"id": eid, "t": etype, "src": src}
        if validate_batch.has_source_revision_asterisk(src):
            item["rev"] = True
        if has_subtitles and etype == "dialogue":
            uid = entry_to_unit.get(eid)
            if uid:
                item["unit"] = uid
                if uid in unit_cands and uid not in emitted_cand_units:
                    item["sub_cands"] = unit_cands[uid]
                    emitted_cand_units.add(uid)
        flow.append(item)

    continuity_tail = [
        {
            "t": item.get("type"),
            "src": item.get("source"),
            "zh": item.get("translation"),
        }
        for item in ((package.get("continuity") or {}).get("entries") or [])[-4:]
        if isinstance(item, dict)
    ]
    annotations = (
        load_subtitle_annotations_for_project(project_file, start_page)
        if has_subtitles
        else []
    )
    style_info = package.get("style_summary") or {}
    payload: dict[str, Any] = {
        "film": package.get("project") or {},
        "has_subtitles": has_subtitles,
        "terms": merged_terms,
        "style": {
            "dialogue_tone": style_info.get("dialogue_tone"),
            "action_style": style_info.get("action_style"),
            "notes": style_info.get("subtitle_style_notes") or [],
            "anchor_examples": anchor.get("examples") or [],
            "previous_tail": continuity_tail,
        },
        "flow": flow,
    }
    if annotations:
        payload["subtitle_annotations"] = annotations
    return payload, prefilled_map, unit_entries


def timestamp_map_from_package(package: dict[str, Any]) -> dict[str, dict[str, Any]]:
    sub_block = package.get("subtitle_candidates") or {}
    items = (
        sub_block.get("subtitle_timestamps")
        or sub_block.get("unique_subtitle_timestamps")
        or []
    )
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        ev_idx = item.get("subtitle_event_index")
        start = item.get("subtitle_start")
        end = item.get("subtitle_end")
        if (
            not isinstance(ev_idx, int)
            or not isinstance(start, (int, float))
            or not isinstance(end, (int, float))
        ):
            continue
        record: dict[str, Any] = {
            "subtitle_event_index": ev_idx,
            "subtitle_start": start,
            "subtitle_end": end,
        }
        conf = item.get("subtitle_match_confidence")
        if conf in {"high", "low"}:
            record["subtitle_match_confidence"] = conf
        for eid in item.get("entry_ids") or []:
            if isinstance(eid, str) and eid not in out:
                out[eid] = record
    return out


def reconstruct_translated_batch(
    draft: dict[str, Any],
    package: dict[str, Any],
    prefilled_map: dict[str, str],
    llm_items_by_id: dict[str, dict[str, Any]],
    unit_entries: dict[str, list[str]],
    batch_id: str,
) -> dict[str, Any]:
    """Assemble full schema-compliant translated batch JSON from prefill + slim delta."""
    has_subtitles = bool(draft.get("has_subtitles", False))
    timestamps = timestamp_map_from_package(package) if has_subtitles else {}

    # Propagate expression-unit subtitle_label across split spoken rows if needed.
    unit_labels: dict[str, str] = {}
    for uid, eids in unit_entries.items():
        for eid in eids:
            sub = (llm_items_by_id.get(eid) or {}).get("sub")
            if sub in validate_batch.SUBTITLE_LABELS:
                unit_labels[uid] = sub
                break
    eid_to_unit = {eid: uid for uid, eids in unit_entries.items() for eid in eids}

    reconstructed_entries: list[dict[str, Any]] = []
    for raw_entry in draft.get("entries") or []:
        if not isinstance(raw_entry, dict):
            continue
        entry = copy.deepcopy(raw_entry)
        eid = str(entry.get("id") or "")
        src = str(entry.get("source") or "")
        has_star = validate_batch.has_source_revision_asterisk(src)
        note_text: str | None = None

        if eid in prefilled_map and eid not in llm_items_by_id:
            entry["translation"] = prefilled_map[eid]
        elif eid in llm_items_by_id:
            item = llm_items_by_id[eid]
            zh = str(item.get("zh") or item.get("translation") or "").strip()
            zh = LEADING_LABEL_RE.sub("", zh).strip()
            if zh:
                entry["translation"] = append_revision_star(zh, has_star)
            raw_note = item.get("note")
            if isinstance(raw_note, str) and raw_note.strip():
                note_text = raw_note.strip()

        if has_subtitles and entry.get("type") == "dialogue":
            item = llm_items_by_id.get(eid) or {}
            sub_label = item.get("sub") or item.get("subtitle_label")
            if sub_label not in validate_batch.SUBTITLE_LABELS:
                uid = eid_to_unit.get(eid)
                if uid and uid in unit_labels:
                    sub_label = unit_labels[uid]
            if sub_label in validate_batch.SUBTITLE_LABELS:
                entry["subtitle_label"] = sub_label
                if sub_label in {"字幕匹配", "字幕差异"} and eid in timestamps:
                    entry.update(timestamps[eid])
        else:
            entry.pop("subtitle_label", None)

        reconstructed_entries.append(entry)
        if note_text:
            reconstructed_entries.append(
                {
                    "id": f"{eid}-note",
                    "type": "note",
                    "pdf_page": entry.get("pdf_page", 1),
                    "display_page": entry.get("display_page", 1),
                    "source": f"SUBTITLE ANNOTATION ({eid})",
                    "translation": note_text,
                }
            )

    result: dict[str, Any] = {
        "version": 1,
        "batch_id": batch_id,
        "source_pages": copy.deepcopy(
            draft.get("source_pages") or {"start": 1, "end": 1}
        ),
        "has_subtitles": has_subtitles,
    }
    if isinstance(draft.get("front_matter"), list) and draft["front_matter"]:
        result["front_matter"] = copy.deepcopy(draft["front_matter"])
    result["entries"] = reconstructed_entries
    return result

"""Pure helper utilities for in-chat interview import staging and checklist state transitions."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
import re
from typing import Any

from app.domains.bank.import_helpers import normalized_title
from app.platform.documents.policy import IMAGE_SUFFIXES

_FAST_TEXT_SUFFIXES = frozenset({".txt", ".md", ".markdown"})
_FAST_TEXT_MAX_BYTES = 2 * 1024 * 1024


def decode_plain_text_fast(data: bytes) -> str:
    """Decode plain UTF-8/GB18030 text files in-process (<5ms) without spawning a subprocess."""
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def partition_import_raw_items(
    raw_items: list[tuple[str, bytes]],
) -> tuple[list[tuple[str, bytes]], list[tuple[str, bytes]], list[tuple[str, bytes]]]:
    """Split uploaded `(filename, bytes)` items into `(image_items, fast_text_items, doc_items)`."""
    image_items: list[tuple[str, bytes]] = []
    fast_text_items: list[tuple[str, bytes]] = []
    doc_items: list[tuple[str, bytes]] = []
    for fname, data in raw_items:
        ext = Path(fname or "").suffix.lower()
        if ext in IMAGE_SUFFIXES:
            image_items.append((fname, data))
        elif ext in _FAST_TEXT_SUFFIXES and len(data) <= _FAST_TEXT_MAX_BYTES:
            fast_text_items.append((fname, data))
        else:
            doc_items.append((fname, data))
    return image_items, fast_text_items, doc_items


def add_import_candidate(
    cand: dict[str, Any],
    source_name: str,
    *,
    by_norm: dict[str, dict[str, Any]],
    candidates: list[dict[str, Any]],
) -> None:
    """Normalize and deduplicate one extracted question candidate by normalized title."""
    title = re.sub(r"\s+", " ", str(cand.get("title") or "").strip())
    if not title or len(title) < 2:
        return
    key = normalized_title(title)
    if not key:
        return
    if key in by_norm:
        sf = by_norm[key].setdefault("source_files", [])
        if source_name not in sf:
            sf.append(source_name)
        return
    entry = {
        "title": title[:500],
        "skill_key": str(cand.get("skill_key") or "agent")[:32],
        "confidence": float(cand.get("confidence", 0.85)),
        "extraction_method": str(cand.get("extraction_method") or "rules"),
        "source_files": list(cand.get("source_files") or [source_name]),
        "draft_answer": str(cand.get("draft_answer") or ""),
        "rubric": cand.get("rubric"),
    }
    by_norm[key] = entry
    candidates.append(entry)


def merge_interview_notes(
    target: list[str],
    incoming: Iterable[str] | None,
    *,
    limit: int = 12,
) -> None:
    """Append unique non-empty interview notes while preserving order up to `limit`."""
    for note in incoming or ():
        if note and note not in target:
            target.append(note)
            if len(target) >= limit:
                break


def resolve_primary_mode(parse_modes: set[str]) -> str:
    if "vision" in parse_modes:
        return "vision"
    if "ocr_fallback" in parse_modes:
        return "ocr_fallback"
    if "doc_rich" in parse_modes:
        return "doc_rich"
    return "text"


def build_source_label(
    attachments_meta: list[dict[str, Any]],
    company: str | None,
    level: str | None,
) -> str:
    file_names = [a["name"] for a in attachments_meta]
    source_label = " + ".join(file_names[:2]) + (f" 等 {len(file_names)} 份" if len(file_names) > 2 else "")
    if not source_label:
        source_label = (company or "粘贴面经") + (f" · {level}" if level else "")
    return source_label


def build_staged_items(item_rows: Iterable[Any]) -> list[dict[str, Any]]:
    staged_items: list[dict[str, Any]] = []
    for idx, item in enumerate(item_rows, 1):
        staged_items.append(
            {
                "item_id": item.id,
                "order_no": idx,
                "title": item.title,
                "suggested_skill_key": item.suggested_skill_key,
                "is_duplicate_of": item.is_duplicate_of,
                "teach_status": "teaching" if idx == 1 else "pending",
                "selected_to_save": item.is_duplicate_of is None,
                "saved_question_id": None,
                "saved_short_code": None,
            }
        )
    return staged_items


def build_staging_payload(
    *,
    import_id: int,
    short_code: str,
    source_label: str,
    primary_mode: str,
    attachments_meta: list[dict[str, Any]],
    interview_notes: list[str],
    review_info: dict[str, Any],
    staged_items: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "import_id": import_id,
        "short_code": short_code,
        "source_label": source_label,
        "parse_mode": primary_mode,
        "attachments": attachments_meta,
        "interview_notes": interview_notes[:12],
        "active_index": 0,
        "show_commit_card": False,
        "committed_at": None,
        "committed_summary": None,
        "source_review": review_info,
        "items": staged_items,
    }


def apply_staging_item_updates(
    staging: dict[str, Any],
    items: list[dict[str, Any]],
    *,
    active_index: int | None = None,
    mark_covered_index: int | None = None,
    toggle_item_id: int | None = None,
    selected_to_save: bool | None = None,
    select_all_new: bool | None = None,
    skip_duplicates: bool | None = None,
    show_commit_card: bool | None = None,
) -> None:
    """Apply pure checklist selection, active-question advancement, and `just_imported` updates."""
    n = len(items)
    if mark_covered_index is not None and 0 <= mark_covered_index < n:
        items[mark_covered_index]["teach_status"] = "covered"

    if active_index is not None:
        clamped = max(0, min(n - 1, int(active_index)))
        prev_idx = int(staging.get("active_index", 0))
        if 0 <= prev_idx < n and prev_idx != clamped and items[prev_idx].get("teach_status") == "teaching":
            items[prev_idx]["teach_status"] = "covered"
        staging["active_index"] = clamped
        if items[clamped].get("teach_status") != "covered":
            items[clamped]["teach_status"] = "teaching"

    if toggle_item_id is not None:
        for entry in items:
            if entry["item_id"] == toggle_item_id:
                entry["selected_to_save"] = (
                    bool(selected_to_save)
                    if selected_to_save is not None
                    else not bool(entry.get("selected_to_save"))
                )
                break

    if select_all_new:
        for entry in items:
            entry["selected_to_save"] = entry.get("is_duplicate_of") is None

    if skip_duplicates:
        for entry in items:
            if entry.get("is_duplicate_of") is not None:
                entry["selected_to_save"] = False

    if show_commit_card is not None:
        staging["show_commit_card"] = bool(show_commit_card)

    if active_index is not None or mark_covered_index is not None or show_commit_card:
        staging["just_imported"] = False

"""Local `interviewbuddy grill` ProjectCard v1 builder and explicit-confirm cloud uploader."""
from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
from typing import Any

from codekit import build_deep_card, build_fast_card, validate_project_card_v1
import httpx


def run_grill(
    repo_path: Path | str,
    *,
    deep: bool = False,
    allow_excerpts: bool = False,
    export_card_path: Path | str | None = None,
    index_db_path: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(repo_path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Repository directory does not exist: {repo_path}")

    builder = build_deep_card if deep else build_fast_card
    card = builder(
        root,
        allow_excerpts=allow_excerpts,
        index_db_path=index_db_path,
    )
    validate_project_card_v1(card)

    exported_path: Path | None = None
    if export_card_path is not None:
        target = Path(export_card_path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
        exported_path = target

    return {
        "card": card,
        "exported_path": str(exported_path) if exported_path else None,
        "preview": build_redaction_preview(card),
    }


def build_redaction_preview(card: dict[str, Any]) -> dict[str, Any]:
    repo = card.get("repo") or {}
    report = card.get("redaction_report") or {}
    return {
        "card_id": card.get("card_id"),
        "phase": card.get("phase"),
        "repo_name": repo.get("name"),
        "commit_sha": repo.get("commit_sha"),
        "file_count": repo.get("file_count", 0),
        "excerpts_included": bool(report.get("excerpts_included", False)),
        "max_excerpt_lines": int(report.get("max_excerpt_lines") or 0),
        "secrets_redacted_count": int(report.get("secrets_redacted_count") or 0),
        "patterns_matched": list(report.get("patterns_matched") or ()),
        "byte_size": int(report.get("byte_size") or len(json.dumps(card, ensure_ascii=False).encode("utf-8"))),
        "modules_count": len(card.get("modules") or ()),
        "weak_points_count": len(card.get("weak_points") or ()),
    }


def push_project_card(
    card: dict[str, Any],
    *,
    server_url: str,
    device_token: str,
    confirm_fn: Callable[[dict[str, Any]], bool],
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    validate_project_card_v1(card)
    preview = build_redaction_preview(card)
    if not confirm_fn(preview):
        return {"pushed": False, "reason": "cancelled_by_user", "preview": preview}

    own_client = client is None
    http = client or httpx.Client(base_url=server_url.rstrip("/"), timeout=30.0)
    try:
        resp = http.post(
            "/api/v1/project-cards/import",
            headers={"Authorization": f"Bearer {device_token}"},
            json=card,
        )
        resp.raise_for_status()
        return {"pushed": True, "preview": preview, "response": resp.json()}
    finally:
        if own_client:
            http.close()


__all__ = ["build_redaction_preview", "push_project_card", "run_grill"]

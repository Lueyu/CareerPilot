"""Markdown export (profile/memory/*.md + Zip) and diff-proposal import for 3-tier memory (Task C2)."""
from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.memory.long_term import (
    AUTONOMOUS_WRITABLE_TYPES,
    SYSTEM_PROTECTED_TYPES,
    VALID_MEMORY_TIERS,
    apply_autonomous_memory_write,
    normalize_tier,
    rollback_memory_item,
)
from app.domains.config_control.audit import record_config_audit
from app.domains.learning.memory import LEARNING_TYPES, invalidate_memory_dependents
from app.models import MemoryItem, ToolInvocation, Workspace
from app.platform.security.chat_secret_guard import scrub_chat_secrets
from app.platform.workspace.authored_store import LocalFileStore

MEMORY_TIERS: tuple[str, ...] = ("core", "long_term", "short_term")
_PEM_HEADER_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_HEADING_RE = re.compile(r"^##\s+(?:\[id:(\d+)\]\s*)?([A-Za-z0-9_.-]+)\s*$")
_META_RE = re.compile(r"^-\s*([a-z_]+)\s*:\s*(.*?)\s*$")


class MemoryImportDiffArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tier: str = Field(default="long_term")
    markdown: str | None = Field(default=None)
    files: dict[str, str] | None = Field(default=None)


def _assert_no_secrets(text: str) -> None:
    scrub = scrub_chat_secrets(text)
    if scrub.redacted or scrub.detected_kinds or _PEM_HEADER_RE.search(text):
        raise HTTPException(status_code=400, detail="导入的记忆文本包含敏感密钥（API Key / Token / 私钥），已拒绝导入。")


def _scrub_for_export(text: str) -> str:
    scrub = scrub_chat_secrets(text or "")
    out = scrub.scrubbed_text if scrub.redacted else (text or "")
    if _PEM_HEADER_RE.search(out):
        out = "[REDACTED_SECRET:pem_private_key]"
    return out


def build_memory_export_files(items: list[MemoryItem]) -> dict[str, str]:
    grouped: dict[str, list[MemoryItem]] = {tier: [] for tier in MEMORY_TIERS}
    for row in sorted(items, key=lambda r: (str(r.tier or "long_term"), int(r.id or 0))):
        t = str(row.tier or "long_term")
        if t not in grouped:
            t = "long_term"
        grouped[t].append(row)

    out: dict[str, str] = {}
    for tier in MEMORY_TIERS:
        lines: list[str] = [f"# Memory Export ({tier})", ""]
        for row in grouped[tier]:
            created = row.created_at.isoformat() if row.created_at else dt.datetime.now(dt.timezone.utc).isoformat()
            src = _scrub_for_export(str(row.source or "USER"))
            body = _scrub_for_export(str(row.content or "").strip())
            lines.extend([
                f"## [id:{row.id}] {row.mtype}",
                f"- memory_id: {row.id}",
                f"- memory_type: {row.mtype}",
                f"- tier: {tier}",
                f"- source: {src}",
                f"- created_at: {created}",
                "",
                body,
                "",
            ])
        out[f"profile/memory/{tier}.md"] = "\n".join(lines).rstrip() + "\n"
    return out


def build_memory_export_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(files):
            zi = zipfile.ZipInfo(filename=path, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, files[path].encode("utf-8"))
    return buf.getvalue()


async def export_memory_bundle(
    session: AsyncSession,
    ws: Workspace,
    *,
    authored_store: Any = None,
) -> tuple[bytes, dict[str, str]]:
    rows = (
        await session.scalars(
            select(MemoryItem)
            .where(MemoryItem.workspace_id == ws.id, MemoryItem.status == MemoryItem.STATUS_ACTIVE)
            .order_by(MemoryItem.id.asc())
        )
    ).all()
    files = build_memory_export_files(list(rows))
    if isinstance(authored_store, LocalFileStore):
        for tier in MEMORY_TIERS:
            await authored_store.put(ws.id, f"memory/{tier}.md", files[f"profile/memory/{tier}.md"])
    return build_memory_export_zip(files), files


def parse_memory_markdown(markdown_text: str, *, default_tier: str = "long_term") -> list[dict[str, Any]]:
    tier_fallback = default_tier if default_tier in VALID_MEMORY_TIERS else "long_term"
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    body_lines: list[str] = []

    def _flush() -> None:
        nonlocal cur, body_lines
        if cur is None:
            return
        body = "\n".join(body_lines).strip()
        if body or cur.get("memory_id") is not None:
            cur["content"] = body
            entries.append(cur)
        cur = None
        body_lines = []

    for line in (markdown_text or "").splitlines():
        m = _HEADING_RE.match(line.strip())
        if m:
            _flush()
            hid = int(m.group(1)) if m.group(1) else None
            cur = {"memory_id": hid, "mtype": m.group(2).strip(), "tier": tier_fallback, "in_meta": True}
            body_lines = []
            continue
        if cur is None:
            continue
        if cur.get("in_meta"):
            mm = _META_RE.match(line.strip())
            if mm:
                key, val = mm.group(1), mm.group(2).strip()
                if key == "memory_id" and val.isdigit():
                    cur["memory_id"] = int(val)
                elif key == "memory_type" and val:
                    cur["mtype"] = val
                elif key == "tier" and val in VALID_MEMORY_TIERS:
                    cur["tier"] = val
                continue
            if line.strip() == "":
                continue
            cur["in_meta"] = False
        body_lines.append(line)
    _flush()
    return [{"memory_id": e["memory_id"], "mtype": e["mtype"], "tier": e["tier"], "content": e["content"]} for e in entries]


async def compute_memory_import_diff(
    session: AsyncSession,
    ws: Workspace,
    *,
    docs_by_tier: dict[str, str],
) -> dict[str, Any]:
    for text in docs_by_tier.values():
        _assert_no_secrets(text)

    parsed_entries: list[dict[str, Any]] = []
    submitted_tiers: set[str] = set()
    for tier, md_text in docs_by_tier.items():
        norm_tier = tier if tier in VALID_MEMORY_TIERS else "long_term"
        submitted_tiers.add(norm_tier)
        parsed_entries.extend(parse_memory_markdown(md_text, default_tier=norm_tier))

    active_rows = (
        await session.scalars(
            select(MemoryItem)
            .where(MemoryItem.workspace_id == ws.id, MemoryItem.status == MemoryItem.STATUS_ACTIVE)
            .order_by(MemoryItem.id.asc())
        )
    ).all()
    by_id: dict[int, MemoryItem] = {int(r.id): r for r in active_rows}

    added: list[dict[str, Any]] = []
    modified: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    for entry in parsed_entries:
        mid = entry["memory_id"]
        mtype = str(entry["mtype"] or "").strip()
        content = re.sub(r"\s+", " ", str(entry["content"] or "").strip())[:600]
        target_tier = normalize_tier(entry["tier"], mtype if mtype in AUTONOMOUS_WRITABLE_TYPES else None)

        if mid is not None and mid in by_id:
            existing = by_id[mid]
            seen_ids.add(mid)
            if existing.mtype in SYSTEM_PROTECTED_TYPES or mtype in SYSTEM_PROTECTED_TYPES:
                if content != re.sub(r"\s+", " ", existing.content.strip()) or mtype != existing.mtype:
                    raise HTTPException(status_code=403, detail=f"系统实证记忆（{existing.mtype}）受保护，禁止通过 Markdown 修改。")
                continue
            if mtype not in AUTONOMOUS_WRITABLE_TYPES:
                raise HTTPException(status_code=400, detail=f"不支持的记忆类型：{mtype}")
            if content != existing.content.strip() or target_tier != existing.tier:
                modified.append({
                    "memory_id": existing.id,
                    "mtype": mtype,
                    "tier": target_tier,
                    "before_content": existing.content,
                    "before_tier": existing.tier,
                    "after_content": content,
                })
            continue

        if mtype in SYSTEM_PROTECTED_TYPES:
            raise HTTPException(status_code=403, detail=f"系统实证记忆类型（{mtype}）受保护，禁止新增或篡改。")
        if mtype not in AUTONOMOUS_WRITABLE_TYPES:
            raise HTTPException(status_code=400, detail=f"不支持的记忆类型：{mtype}")
        if content:
            added.append({"mtype": mtype, "tier": target_tier, "content": content})

    removed: list[dict[str, Any]] = []
    for row in active_rows:
        if row.mtype in SYSTEM_PROTECTED_TYPES or row.mtype not in AUTONOMOUS_WRITABLE_TYPES:
            continue
        if row.tier in submitted_tiers and int(row.id) not in seen_ids:
            removed.append({"memory_id": row.id, "mtype": row.mtype, "tier": row.tier, "content": row.content})

    diff_fields: list[dict[str, Any]] = []
    for item in added:
        diff_fields.append({"field": f"add:{item['mtype']}", "label": f"新增 {item['mtype']}", "before": "无", "after": item["content"][:160]})
    for item in modified:
        diff_fields.append({"field": f"memory:{item['memory_id']}", "label": f"修改 {item['mtype']} #{item['memory_id']}", "before": item["before_content"][:160], "after": item["after_content"][:160]})
    for item in removed:
        diff_fields.append({"field": f"memory:{item['memory_id']}", "label": f"移除 {item['mtype']} #{item['memory_id']}", "before": item["content"][:160], "after": "归档移除"})

    return {"added": added, "modified": modified, "removed": removed, "diff_fields": diff_fields}


async def apply_memory_import_diff(
    session: AsyncSession,
    ws_id: int,
    diff: dict[str, Any],
) -> dict[str, Any]:
    undo_steps: list[dict[str, Any]] = []
    now = dt.datetime.now(dt.timezone.utc)

    for item in diff.get("modified") or ():
        row = await session.scalar(
            select(MemoryItem).where(MemoryItem.id == int(item["memory_id"]), MemoryItem.workspace_id == ws_id).with_for_update()
        )
        if row is None:
            continue
        prev = {"old_id": row.id, "tier": row.tier, "new_id": None}
        if item["after_content"] != row.content.strip():
            res = await apply_autonomous_memory_write(
                session, ws_id, mtype=row.mtype, content=item["after_content"], tier=item["tier"],
                slot_key=row.slot_key, source="USER", source_ref=f"memory:{row.id}",
                confidence=1.0, reason="Markdown 差异导入更新", supersedes_id=row.id, embed=False,
            )
            new_item = res.get("item")
            if new_item is not None:
                prev["new_id"] = int(new_item.id)
        else:
            row.tier = item["tier"]
            row.updated_at = now
            await session.flush()
        undo_steps.append({"kind": "update", "before": prev})

    for item in diff.get("added") or ():
        res = await apply_autonomous_memory_write(
            session, ws_id, mtype=item["mtype"], content=item["content"], tier=item["tier"],
            source="USER", source_ref="memory:markdown_import", confidence=1.0, reason="Markdown 导入新增", embed=False,
        )
        created = res.get("item")
        if created is not None:
            undo_steps.append({"kind": "create", "before": {"created_id": int(created.id)}})

    for item in diff.get("removed") or ():
        row = await session.scalar(
            select(MemoryItem).where(MemoryItem.id == int(item["memory_id"]), MemoryItem.workspace_id == ws_id).with_for_update()
        )
        if row is None or row.status != MemoryItem.STATUS_ACTIVE:
            continue
        undo_steps.append({"kind": "delete", "before": {"memory_id": row.id, "prev_status": row.status, "prev_freshness": row.freshness}})
        row.status = MemoryItem.STATUS_DISMISSED
        row.revision = int(row.revision or 1) + 1
        row.updated_at = now
        if row.mtype in LEARNING_TYPES:
            await invalidate_memory_dependents(session, ws_id, row.id, "Markdown 导入移除")
        await session.flush()

    return {"steps": undo_steps, "summary": f"应用 Markdown 记忆变更：新增 {len(diff.get('added') or ())}、修改 {len(diff.get('modified') or ())}、移除 {len(diff.get('removed') or ())}"}


async def import_diff_memory_op(session: AsyncSession, ctx: Any, params: Any) -> dict[str, Any]:
    args = params if isinstance(params, MemoryImportDiffArgs) else MemoryImportDiffArgs.model_validate(params)
    ws_id = int(getattr(ctx, "workspace_id"))
    ws = await session.get(Workspace, ws_id)
    if ws is None:
        raise ValueError(f"Workspace #{ws_id} not found")
    docs: dict[str, str] = {}
    if args.files:
        for path, text in args.files.items():
            tier_name = "long_term"
            for candidate in MEMORY_TIERS:
                if path.endswith(f"{candidate}.md"):
                    tier_name = candidate
                    break
            docs[tier_name] = text
    elif args.markdown is not None:
        t = args.tier if args.tier in VALID_MEMORY_TIERS else "long_term"
        docs[t] = args.markdown
    diff = await compute_memory_import_diff(session, ws, docs_by_tier=docs)
    diff.pop("diff_fields", None)
    applied = await apply_memory_import_diff(session, ws_id, diff)
    return {
        "ok": True,
        "summary": applied["summary"],
        "target_ref": f"memory:batch:{ws_id}",
        "before": {"steps": applied["steps"]},
        "after": {"added": len(diff["added"]), "modified": len(diff["modified"]), "removed": len(diff["removed"])},
        "client_effects": [{"type": "refresh_context"}],
    }


async def undo_memory_import_diff(session: AsyncSession, ctx: Any, before: dict[str, Any]) -> dict[str, Any]:
    ws_id = int(getattr(ctx, "workspace_id"))
    for step in reversed(before.get("steps") or ()):
        kind = step.get("kind")
        sb = step.get("before") or {}
        if kind == "create" and sb.get("created_id"):
            await rollback_memory_item(session, ws_id, int(sb["created_id"]))
        elif kind == "update":
            if sb.get("new_id"):
                await rollback_memory_item(session, ws_id, int(sb["new_id"]))
            elif sb.get("old_id") and sb.get("tier"):
                row = await session.scalar(select(MemoryItem).where(MemoryItem.id == int(sb["old_id"]), MemoryItem.workspace_id == ws_id))
                if row is not None:
                    row.tier = str(sb["tier"])
        elif kind == "delete" and sb.get("memory_id"):
            row = await session.scalar(select(MemoryItem).where(MemoryItem.id == int(sb["memory_id"]), MemoryItem.workspace_id == ws_id))
            if row is not None:
                row.status = str(sb.get("prev_status") or MemoryItem.STATUS_ACTIVE)
                row.freshness = str(sb.get("prev_freshness") or "CURRENT")
    await session.flush()
    return {"ok": True, "client_effects": [{"type": "refresh_context"}]}


async def _commit_memory_import_diff(session: AsyncSession, inv: ToolInvocation, _now: dt.datetime) -> dict[str, Any]:
    diff = dict((inv.arguments_json or {}).get("diff") or {})
    applied = await apply_memory_import_diff(session, inv.workspace_id, diff)
    audit = await record_config_audit(
        session,
        workspace_id=inv.workspace_id,
        domain="learning",
        action="memory.import_diff",
        risk_tier="T2",
        target_ref=f"memory:batch:{inv.workspace_id}",
        summary=applied["summary"],
        before={"_undo_kind": "resource_op", "_resource_kind": "memory", "_undo_op": "import_diff", "before": {"steps": applied["steps"]}},
        after={"added": len(diff.get("added") or ()), "modified": len(diff.get("modified") or ()), "removed": len(diff.get("removed") or ())},
        undo_supported=True,
    )
    return {"ok": True, "audit_id": audit.id, "summary": applied["summary"], "client_effects": [{"type": "refresh_context"}]}


def _ensure_import_committer_registered() -> None:
    from app.ai.harness.tools.hitl import register_hitl_committer

    register_hitl_committer("memory.import_diff", _commit_memory_import_diff)


async def execute_memory_import_diff(
    session: AsyncSession,
    ws: Workspace,
    *,
    docs_by_tier: dict[str, str],
) -> dict[str, Any]:
    diff = await compute_memory_import_diff(session, ws, docs_by_tier=docs_by_tier)
    diff_fields = diff.pop("diff_fields", [])
    if not (diff["added"] or diff["modified"] or diff["removed"]):
        return {"status": "noop", "applied": False, "diff": diff, "diff_fields": []}

    approval_mode = str(((ws.preferences or {}).get("memory") or {}).get("edit_approval") or "required").strip().lower()
    if approval_mode == "required":
        _ensure_import_committer_registered()
        inv = ToolInvocation(
            workspace_id=ws.id,
            tool_call_id=f"memory_import_diff:{uuid4().hex[:12]}",
            tool_name="memory.import_diff",
            side_effect_level="PROPOSAL_WRITE",
            idempotency_key=f"memory_import_diff:{ws.id}:{uuid4().hex}",
            status=ToolInvocation.STATUS_PENDING,
            arguments_json={"diff": diff},
            summary_json={
                "title": "确认 Markdown 记忆变更",
                "summary": f"待审批变更：新增 {len(diff['added'])}、修改 {len(diff['modified'])}、移除 {len(diff['removed'])}",
                "risk_tier": "T2",
                "diff_fields": diff_fields,
                "diff": diff,
            },
        )
        session.add(inv)
        await session.commit()
        await session.refresh(inv)
        return {
            "status": "pending_approval",
            "applied": False,
            "invocation_id": inv.id,
            "diff": diff,
            "diff_fields": diff_fields,
        }

    applied = await apply_memory_import_diff(session, ws.id, diff)
    audit = await record_config_audit(
        session,
        workspace_id=ws.id,
        domain="learning",
        action="memory.import_diff",
        risk_tier="T1",
        target_ref=f"memory:batch:{ws.id}",
        summary=applied["summary"],
        before={"_undo_kind": "resource_op", "_resource_kind": "memory", "_undo_op": "import_diff", "before": {"steps": applied["steps"]}},
        after={"added": len(diff["added"]), "modified": len(diff["modified"]), "removed": len(diff["removed"])},
        undo_supported=True,
    )
    await session.commit()
    return {
        "status": "applied",
        "applied": True,
        "audit_id": audit.id,
        "audit_ids": [audit.id],
        "diff": diff,
        "diff_fields": diff_fields,
    }

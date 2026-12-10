"""ProjectCodeSourceBridge implementing CodeSourceBridge over DB ProjectAnalysis snapshots & authorized folders."""
from __future__ import annotations

import ast
import asyncio
from collections.abc import Mapping, Sequence
import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.project.sources import is_safe_source_path
from app.domains.study.authorized_folder import (
    has_authorized_folder,
    list_authorized_folder_files,
    read_authorized_folder_lines,
    search_authorized_folder_files,
)
from app.domains.study.project_evidence import Search, _allowed_path, _snapshot_files, _source_lines
from app.models import Project, ProjectAnalysis

_SYM_DEF_RE = re.compile(
    r"^\s*(?:(?:export|default|public|private|static|pub|async)\s+)*"
    r"(?:def|class|function|fn|func|struct|interface|type)\s+([A-Za-z_]\w*)"
)


def _norm_safe_path(raw: str) -> str:
    norm = str(raw or "").replace("\\", "/").strip().lstrip("/")
    if not norm or ".." in norm.split("/") or not is_safe_source_path(norm) or not _allowed_path(norm):
        raise ValueError(f"不安全或受限制的代码路径：{raw!r}")
    return norm


def _extract_python_skeleton(text: str) -> list[dict[str, Any]]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    items: list[dict[str, Any]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [a.arg for a in node.args.args[:6]]
            items.append({"kind": "function", "name": node.name, "line": node.lineno, "signature": f"def {node.name}({', '.join(args)})"})
        elif isinstance(node, ast.ClassDef):
            methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))][:10]
            items.append({"kind": "class", "name": node.name, "line": node.lineno, "methods": methods})
    return items[:40]


def _extract_generic_skeleton(lines: list[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        m = _SYM_DEF_RE.match(line)
        if m:
            items.append({"kind": "symbol", "name": m.group(1), "line": idx, "signature": line.strip()[:140]})
            if len(items) >= 40:
                break
    return items


async def _resolve_project_and_analysis(
    session: AsyncSession,
    ctx: Any,
    repo: str | None = None,
) -> tuple[Project | None, ProjectAnalysis | None]:
    ws_id = int(getattr(ctx, "workspace_id"))
    pid = getattr(ctx, "project_id", None)
    stmt = select(Project).where(Project.workspace_id == ws_id, Project.archived_at.is_(None))
    proj: Project | None = None
    if repo and repo.strip():
        r_clean = repo.strip().lower()
        rows = (await session.scalars(stmt.order_by(Project.id.desc()).limit(20))).all()
        proj = next((p for p in rows if r_clean in (p.name or "").lower() or r_clean in (p.repo or "").lower() or r_clean == str(p.id)), None)
    elif pid is not None:
        proj = await session.scalar(stmt.where(Project.id == int(pid)))
    else:
        rows = (await session.scalars(stmt.order_by(Project.id.desc()).limit(2))).all()
        proj = rows[0] if len(rows) == 1 else None
    if proj is None:
        return None, None
    aq = select(ProjectAnalysis).where(
        ProjectAnalysis.workspace_id == ws_id,
        ProjectAnalysis.project_id == proj.id,
        or_(
            (ProjectAnalysis.status == "SUCCESS") & (ProjectAnalysis.pipeline_version == "legacy"),
            ProjectAnalysis.report_status.in_(("VALID", "PARTIAL")),
        ),
    ).order_by((ProjectAnalysis.generation == proj.generation).desc())
    if proj.last_seen_sha:
        aq = aq.order_by((func.lower(ProjectAnalysis.source_revision) == proj.last_seen_sha.lower()).desc().nulls_last())
    if proj.latest_valid_analysis_id is not None:
        aq = aq.order_by((ProjectAnalysis.id == proj.latest_valid_analysis_id).desc())
    analysis = await session.scalar(aq.order_by(ProjectAnalysis.id.desc()).limit(1))
    return proj, analysis


def _load_snapshot_lines_map(analysis: ProjectAnalysis, proj: Project, query_terms: str = "") -> dict[str, tuple[str, list[str]]]:
    search = Search.from_question(query_terms or "")
    files, _ = _snapshot_files(analysis, proj, search)
    if files or query_terms:
        return files
    raw_snap = analysis.snapshot if isinstance(analysis.snapshot, dict) else {}
    out: dict[str, tuple[str, list[str]]] = {}
    limits: set[str] = set()
    for rec in (raw_snap.get("files") or [])[:256]:
        if not isinstance(rec, dict):
            continue
        p = rec.get("path")
        txt = rec.get("content")
        if isinstance(p, str) and isinstance(txt, str) and _allowed_path(p):
            lines = _source_lines(txt, limits)
            if lines:
                out[p] = (str(analysis.source_revision or ""), lines)
    return out


class ProjectCodeSourceBridge:
    """Safe read-only CodeSourceBridge over DB ProjectAnalysis snapshots & authorized folders."""

    async def list_tree(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        path: str = "",
        max_depth: int = 3,
        limit: int = 200,
    ) -> dict[str, Any]:
        del max_depth
        proj, analysis = await _resolve_project_and_analysis(session, ctx, repo=repo)
        if proj is None:
            ws_id = int(getattr(ctx, "workspace_id"))
            sid = getattr(ctx, "session_id", None)
            if has_authorized_folder(ws_id, sid):
                res = list_authorized_folder_files(ws_id, sid, prefix=path or None, limit=limit)
                return {"ok": True, "entries": [{"path": p} for p in res.get("files", [])]}
            return {"ok": False, "error_code": "project_not_bound", "entries": []}
        prefix = path.replace("\\", "/").strip().lstrip("/")
        if prefix and (".." in prefix.split("/") or not is_safe_source_path(prefix + "/a.py")):
            raise ValueError(f"不安全路径前缀：{path!r}")
        paths: list[str] = []
        if analysis is not None:
            fmap = await asyncio.to_thread(_load_snapshot_lines_map, analysis, proj)
            paths = sorted(fmap.keys())
        elif isinstance(proj.meta, dict) and isinstance(proj.meta.get("file_tree_sample"), list):
            paths = [str(p) for p in proj.meta["file_tree_sample"] if isinstance(p, str) and _allowed_path(p)]
        if prefix:
            paths = [p for p in paths if p.startswith(prefix)]
        return {"ok": True, "project_id": proj.id, "entries": [{"path": p} for p in paths[: max(1, min(limit, 500))]]}

    async def read_skeletons(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        paths: Sequence[str] = (),
    ) -> dict[str, Any]:
        clean_paths = [_norm_safe_path(p) for p in paths][:20]
        proj, analysis = await _resolve_project_and_analysis(session, ctx, repo=repo)
        if proj is None or analysis is None:
            return {"ok": False, "error_code": "snapshot_unavailable", "skeletons": []}
        fmap = await asyncio.to_thread(_load_snapshot_lines_map, analysis, proj)
        skeletons: list[dict[str, Any]] = []
        for p in clean_paths:
            hit = fmap.get(p)
            if hit is None:
                continue
            _, lines = hit
            text = "\n".join(lines)
            syms = _extract_python_skeleton(text) if p.endswith(".py") else _extract_generic_skeleton(lines)
            skeletons.append({"path": p, "total_lines": len(lines), "symbols": syms})
        return {"ok": True, "project_id": proj.id, "skeletons": skeletons}

    async def read_slices(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        slices: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        validated: list[tuple[str, int, int]] = []
        for sl in slices[:12]:
            p = _norm_safe_path(str(sl.get("path") or ""))
            s_ln = max(1, int(sl.get("start_line") or 1))
            e_ln = max(s_ln, int(sl.get("end_line") or (s_ln + 79)))
            if e_ln - s_ln > 150:
                raise ValueError("单次代码片段读取上限为 150 行。")
            validated.append((p, s_ln, e_ln))
        proj, analysis = await _resolve_project_and_analysis(session, ctx, repo=repo)
        ws_id = int(getattr(ctx, "workspace_id"))
        sid = getattr(ctx, "session_id", None)
        if proj is None:
            if has_authorized_folder(ws_id, sid):
                out = [read_authorized_folder_lines(ws_id, sid, path=p, start_line=s, end_line=e) for p, s, e in validated]
                return {"ok": True, "slices": out}
            return {"ok": False, "error_code": "project_not_bound", "slices": []}
        if analysis is None:
            return {"ok": False, "error_code": "snapshot_unavailable", "slices": []}
        fmap = await asyncio.to_thread(_load_snapshot_lines_map, analysis, proj)
        out_slices: list[dict[str, Any]] = []
        for p, s_ln, e_ln in validated:
            hit = fmap.get(p)
            if hit is None:
                out_slices.append({"path": p, "found": False, "content": ""})
                continue
            rev, lines = hit
            total = len(lines)
            end_c = min(e_ln, total)
            chunk = [f"{ln}: {lines[ln - 1]}" for ln in range(s_ln, end_c + 1)] if s_ln <= total else []
            out_slices.append({
                "path": p, "found": True, "revision": rev,
                "start_line": s_ln, "end_line": end_c, "total_lines": total, "content": "\n".join(chunk),
            })
        return {"ok": True, "project_id": proj.id, "slices": out_slices}

    async def search_text(
        self,
        session: AsyncSession,
        ctx: Any,
        *,
        repo: str | None = None,
        query: str = "",
        path_prefix: str = "",
        limit: int = 30,
    ) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            raise ValueError("search_text 需要非空 query。")
        prefix = path_prefix.replace("\\", "/").strip().lstrip("/")
        if prefix and (".." in prefix.split("/") or not is_safe_source_path(prefix + "/a.py")):
            raise ValueError(f"不安全路径前缀：{path_prefix!r}")
        proj, analysis = await _resolve_project_and_analysis(session, ctx, repo=repo)
        ws_id = int(getattr(ctx, "workspace_id"))
        sid = getattr(ctx, "session_id", None)
        if proj is None:
            if has_authorized_folder(ws_id, sid):
                return search_authorized_folder_files(ws_id, sid, query=q, path_prefix=prefix or None, max_results=limit)
            return {"ok": False, "error_code": "project_not_bound", "matches": []}
        if analysis is None:
            return {"ok": False, "error_code": "snapshot_unavailable", "matches": []}
        fmap = await asyncio.to_thread(_load_snapshot_lines_map, analysis, proj)
        q_low = q.lower()
        matches: list[dict[str, Any]] = []
        cap = max(1, min(limit, 50))
        for p, (_, lines) in sorted(fmap.items()):
            if prefix and not p.startswith(prefix):
                continue
            for idx, line in enumerate(lines, start=1):
                if q_low in line.lower():
                    matches.append({"path": p, "line": idx, "excerpt": line[:240]})
                    if len(matches) >= cap:
                        return {"ok": True, "project_id": proj.id, "matches": matches}
        return {"ok": True, "project_id": proj.id, "matches": matches}

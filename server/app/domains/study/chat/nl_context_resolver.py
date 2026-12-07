"""Natural-language context auto-resolution for Study Chat turns.

Automatically detects:
1. Inline `/skill` commands in message text (e.g. `/grill CareerPilot`).
2. Workspace `Project` names / `owner/repo` / repo URLs mentioned in natural language.
3. External public URLs / GitHub links mentioned in natural language (SSRF-guarded preview).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import html
import re
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.study.builtin_skills import (
    get_skill_spec,
    parse_inline_slash_skills,
    resolve_skills_primary_route,
)
from app.models.project import Project
from app.platform.security.outbound import OutboundPolicyError, model_client, validate_model_url

_URL_RE = re.compile(r"https?://[^\s<>\"'`\)\]\},;]+", re.IGNORECASE)
_GITHUB_REPO_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/|$)",
    re.IGNORECASE,
)
_SCRIPT_STYLE_RE = re.compile(r"<(?:script|style|noscript|svg)[^>]*>.*?</(?:script|style|noscript|svg)>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_MAX_INLINE_URLS = 2
_MAX_URL_EXCERPT_CHARS = 3600
_INLINE_URL_TIMEOUT_S = 3.5


@dataclass(frozen=True)
class FastSkillRouteDecision:
    tier_used: str = "explicit_skill"
    route_mode: str = "skill_direct"
    cache_hit: bool = False
    confidence: float = 1.0
    role: str = "coach"
    action: str = "explain"
    panel_intent: str | None = None
    needs_clarification: bool = False
    clarification_options: tuple[str, ...] = ()
    matched_rule_id: str | None = None


def resolve_turn_skills(coach: dict[str, Any], question: str) -> tuple[list[str], FastSkillRouteDecision | None]:
    """Merge explicit `active_skills` / `active_skill` and inline `/skill` commands in `question`."""
    raw_ids: list[str] = []
    for item in coach.get("active_skills") or []:
        if isinstance(item, str) and item.strip():
            raw_ids.append(item.strip().lstrip("/").lower())
    single = coach.get("active_skill")
    if isinstance(single, str) and single.strip():
        raw_ids.append(single.strip().lstrip("/").lower())
    inline_ids, _cleaned = parse_inline_slash_skills(question)
    raw_ids.extend(inline_ids)

    seen: set[str] = set()
    skill_ids: list[str] = []
    for sid in raw_ids:
        spec = get_skill_spec(sid)
        if spec is not None and spec.id not in seen:
            seen.add(spec.id)
            skill_ids.append(spec.id)

    if not skill_ids:
        return [], None

    coach["active_skills"] = list(skill_ids)
    coach["active_skill"] = skill_ids[0]
    role, action, panel_intent = resolve_skills_primary_route(skill_ids)
    decision = FastSkillRouteDecision(
        role=role or "coach",
        action=action or "explain",
        panel_intent=panel_intent,
        matched_rule_id=f"skill:{'+'.join(skill_ids[:3])}",
    )
    return skill_ids, decision


def _matches_project_token(text_low: str, token: str) -> bool:
    tok = (token or "").strip().lower()
    if len(tok) < 3:
        return False
    if tok.isascii():
        return bool(re.search(rf"(?<![a-z0-9_]){re.escape(tok)}(?![a-z0-9_])", text_low))
    return tok in text_low


async def match_project_by_natural_language(
    session: AsyncSession,
    workspace_id: int,
    question: str,
) -> tuple[int | None, set[str]]:
    """Return `(matched_project_id, workspace_repo_urls_lower)` if `question` mentions a workspace project."""
    text = (question or "").strip()
    if not text:
        return None, set()
    rows = (
        await session.scalars(
            select(Project)
            .where(Project.workspace_id == workspace_id, Project.archived_at.is_(None))
            .order_by(Project.id.desc())
            .limit(40)
        )
    ).all()
    if not rows:
        return None, set()

    text_low = text.lower()
    repo_urls: set[str] = set()
    best_id: int | None = None
    best_score = 0

    for proj in rows:
        url_low = (proj.repo_url or "").strip().rstrip("/").lower()
        if url_low:
            repo_urls.add(url_low)
        owner = (proj.owner or "").strip()
        repo = (proj.repo or "").strip()
        name = (proj.name or "").strip()

        score = 0
        if url_low and url_low in text_low:
            score = 100
        elif owner and repo and f"{owner}/{repo}".lower() in text_low:
            score = 90
        elif repo and _matches_project_token(text_low, repo):
            score = 80 + min(len(repo), 15)
        elif name and _matches_project_token(text_low, name):
            score = 70 + min(len(name), 15)

        if score > best_score:
            best_score = score
            best_id = proj.id

    return best_id, repo_urls


def extract_inline_urls(question: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in _URL_RE.finditer(question or ""):
        url = match.group(0).rstrip(".,;:!?。，；：！？")
        if url and url.lower() not in seen:
            seen.add(url.lower())
            found.append(url)
        if len(found) >= _MAX_INLINE_URLS:
            break
    return found


async def _fetch_github_preview(owner: str, repo: str, url: str) -> dict[str, Any] | None:
    api_url = f"https://api.github.com/repos/{owner}/{repo}"
    readme_url = f"https://api.github.com/repos/{owner}/{repo}/readme"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "CareerPilot-InlineUrl/1.0"}
    parts: list[str] = [f"GitHub 仓库：{owner}/{repo} ({url})"]
    try:
        await validate_model_url(api_url)
        async with model_client(api_url, timeout=_INLINE_URL_TIMEOUT_S) as client:
            meta_resp = await client.get(api_url, headers=headers)
            if meta_resp.status_code == 200:
                meta = meta_resp.json()
                desc = str(meta.get("description") or "").strip()
                lang = str(meta.get("language") or "").strip()
                topics = ", ".join(str(t) for t in (meta.get("topics") or [])[:8])
                if desc:
                    parts.append(f"简介：{desc}")
                if lang or topics:
                    parts.append(f"语言/标签：{lang}{(' | ' + topics) if topics else ''}")
            rm_resp = await client.get(
                readme_url,
                headers={**headers, "Accept": "application/vnd.github.raw+json"},
            )
            if rm_resp.status_code == 200 and rm_resp.text:
                parts.append("README 摘录：\n" + rm_resp.text[:2400].strip())
    except (OutboundPolicyError, Exception):
        return None
    body = "\n".join(parts)[:_MAX_URL_EXCERPT_CHARS]
    return {
        "kind": "inline_url_context",
        "id": f"url:{owner}/{repo}",
        "label": f"GitHub 链接：{owner}/{repo}",
        "text": body,
        "provenance": "inline_url",
    }


async def _fetch_generic_url_preview(url: str) -> dict[str, Any] | None:
    try:
        await validate_model_url(url)
        async with model_client(url, timeout=_INLINE_URL_TIMEOUT_S) as client:
            resp = await client.get(url, headers={"User-Agent": "CareerPilot-InlineUrl/1.0"})
            if resp.status_code >= 400:
                return None
            raw = resp.text[:40000]
    except (OutboundPolicyError, Exception):
        return None
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
    title = _WS_RE.sub(" ", html.unescape(title_match.group(1))).strip()[:120] if title_match else urlparse(url).netloc
    cleaned = _SCRIPT_STYLE_RE.sub(" ", raw)
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = _WS_RE.sub(" ", html.unescape(cleaned)).strip()
    if not cleaned:
        return None
    return {
        "kind": "inline_url_context",
        "id": f"url:{url[:80]}",
        "label": f"在线链接：{title}",
        "text": f"来源：{url}\n\n{cleaned[:_MAX_URL_EXCERPT_CHARS]}",
        "provenance": "inline_url",
    }


async def fetch_inline_url_sources(
    question: str,
    *,
    skip_repo_urls: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Fetch bounded SSRF-safe previews for public URLs mentioned directly in chat text."""
    urls = extract_inline_urls(question)
    if not urls:
        return []
    skip = {u.rstrip("/").lower() for u in (skip_repo_urls or set())}
    coros = []
    for url in urls:
        norm = url.rstrip("/").lower()
        if norm in skip:
            continue
        gh = _GITHUB_REPO_RE.match(url)
        if gh:
            coros.append(_fetch_github_preview(gh.group(1), gh.group(2), url))
        else:
            coros.append(_fetch_generic_url_preview(url))
    if not coros:
        return []
    results = await asyncio.gather(*coros, return_exceptions=True)
    return [r for r in results if isinstance(r, dict)]

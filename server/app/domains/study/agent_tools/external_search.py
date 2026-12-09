"""Pluggable web search providers (Bocha / Tavily / Brave / SearXNG) + zero-key GitHub public repo search."""
from __future__ import annotations

import json
import logging
from typing import Any, Literal
from urllib.parse import quote

import httpx
from pydantic import Field

from app.ai.harness.tools.registry import StrictToolArgs
from app.domains.project import source_ingest as _si

logger = logging.getLogger(__name__)
_UNTRUSTED = "UNTRUSTED_SOURCE_V1"


class WebSearchArgs(StrictToolArgs):
    query: str = Field(min_length=2, max_length=300, description="Search query for web pages, technical docs, or public open-source repos.")
    focus: Literal["general", "github", "tech_docs"] = Field(
        default="general",
        description="`github` searches public GitHub repositories directly; `general`/`tech_docs` uses configured web search provider with GitHub fallback.",
    )
    max_results: int = Field(default=5, ge=1, le=8, description="Maximum search results (1-8).")


async def _post_json_safe(
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str],
    timeout: float = 8.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bool, int, dict[str, Any]]:
    try:
        clean_url = await _si._vet_url_hop(url, timeout=min(4.0, timeout))
    except Exception:
        return False, 0, {}
    kwargs: dict[str, Any] = {"timeout": timeout, "follow_redirects": False}
    if transport is not None:
        kwargs["transport"] = transport
    try:
        async with httpx.AsyncClient(**kwargs) as client:
            resp = await client.post(clean_url, json=payload, headers=headers)
            if 200 <= resp.status_code < 300:
                return True, resp.status_code, resp.json()
            return False, resp.status_code, {}
    except Exception:
        return False, 0, {}


async def _search_github_repos(
    query: str,
    max_results: int,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    token = await _si._resolve_github_token()
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/search/repositories?q={quote(query)}&per_page={max_results}"
    out = await _si.safe_fetch_external_url(url, headers=headers, transport=transport)
    if not out.ok:
        return []
    try:
        items = json.loads(out.body or "{}").get("items") or []
    except Exception:
        return []
    results: list[dict[str, Any]] = []
    for it in items[:max_results]:
        if not isinstance(it, dict):
            continue
        results.append({
            "title": str(it.get("full_name") or it.get("name") or ""),
            "url": str(it.get("html_url") or ""),
            "snippet": f"[{it.get('language') or 'Repo'} | ★{it.get('stargazers_count', 0)}] {str(it.get('description') or '')[:240]}",
        })
    return results


async def run_web_search(
    args: WebSearchArgs,
    keys: dict[str, str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    if args.focus == "github":
        gh_hits = await _search_github_repos(args.query, args.max_results, transport=transport)
        return {
            "ok": True,
            "status": "ok",
            "provider": "github_public_search",
            "general_web_search_configured": bool(keys),
            "query": args.query,
            "results": gh_hits,
            "source_authority": _UNTRUSTED,
            "untrusted": True,
        }

    if "bocha" in keys:
        ok, status, data = await _post_json_safe(
            "https://api.bochaai.com/v1/web-search",
            {"query": args.query, "count": args.max_results, "summary": True},
            headers={"Authorization": f"Bearer {keys['bocha']}", "Content-Type": "application/json"},
            transport=transport,
        )
        if ok:
            pages = ((data.get("data") or {}).get("webPages") or {}).get("value") or []
            hits = [
                {"title": str(p.get("name") or "")[:140], "url": str(p.get("url") or ""), "snippet": str(p.get("summary") or p.get("snippet") or "")[:320]}
                for p in pages[: args.max_results]
                if isinstance(p, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "bocha", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }
        logger.debug("bocha_web_search_failed status=%s", status)

    if "tavily" in keys:
        ok, status, data = await _post_json_safe(
            "https://api.tavily.com/search",
            {"api_key": keys["tavily"], "query": args.query, "max_results": args.max_results, "search_depth": "basic"},
            headers={"Content-Type": "application/json"},
            transport=transport,
        )
        if ok:
            hits = [
                {"title": str(r.get("title") or "")[:140], "url": str(r.get("url") or ""), "snippet": str(r.get("content") or "")[:320]}
                for r in (data.get("results") or [])[: args.max_results]
                if isinstance(r, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "tavily", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }
        logger.debug("tavily_web_search_failed status=%s", status)

    if "brave" in keys:
        out = await _si.safe_fetch_external_url(
            f"https://api.search.brave.com/res/v1/web/search?q={quote(args.query)}&count={args.max_results}",
            headers={"Accept": "application/json", "X-Subscription-Token": keys["brave"]},
            transport=transport,
        )
        if out.ok:
            data = json.loads(out.body or "{}")
            hits = [
                {"title": str(r.get("title") or "")[:140], "url": str(r.get("url") or ""), "snippet": str(r.get("description") or "")[:320]}
                for r in ((data.get("web") or {}).get("results") or [])[: args.max_results]
                if isinstance(r, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "brave", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }

    if "searxng" in keys:
        out = await _si.safe_fetch_external_url(
            f"{keys['searxng']}/search?q={quote(args.query)}&format=json",
            headers={"Accept": "application/json"},
            transport=transport,
        )
        if out.ok:
            data = json.loads(out.body or "{}")
            hits = [
                {"title": str(r.get("title") or "")[:140], "url": str(r.get("url") or ""), "snippet": str(r.get("content") or "")[:320]}
                for r in (data.get("results") or [])[: args.max_results]
                if isinstance(r, dict)
            ]
            return {
                "ok": True, "status": "ok", "provider": "searxng", "general_web_search_configured": True,
                "query": args.query, "results": hits, "source_authority": _UNTRUSTED, "untrusted": True,
            }

    gh_hits = await _search_github_repos(args.query, args.max_results, transport=transport)
    return {
        "ok": True,
        "status": "ok",
        "provider": "github_public_fallback",
        "general_web_search_configured": False,
        "configuration_hint": "未配置通用全网搜索 Key（BOCHA_API_KEY / TAVILY_API_KEY / BRAVE_SEARCH_API_KEY / SEARXNG_BASE_URL），已自动通过 GitHub 公开仓库搜索检索。",
        "query": args.query,
        "results": gh_hits,
        "source_authority": _UNTRUSTED,
        "untrusted": True,
    }

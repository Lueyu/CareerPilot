"""Multi-source project ingestion engine facade: platform classification, SSRF-safe fetching, and dispatch."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import ipaddress
import logging
import re
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from app.domains.project.source_codehosts import (
    _fetch_bitbucket_bundle,
    _fetch_gitcode_bundle,
    _fetch_gitee_bundle,
    _fetch_github_bundle,
    _fetch_gitlab_bundle,
)
from app.domains.project.source_text import (
    MAX_MULTI_PROJECTS,
    _clean_project_heading,
    _failed_bundle,
    _fetch_webpage_bundle,
    _split_project_blocks,
    detect_blocked_page,
    enrich_multi_projects_with_llm,
    extract_projects_from_text,
    extract_structured_html,
    format_json_resume_to_text,
)
from app.platform.security.outbound import ModelOutboundPolicy, OutboundPolicyError, parse_endpoint, vetted_target

logger = logging.getLogger(__name__)

MAX_REMOTE_BYTES = 512 * 1024
MAX_REDIRECTS = 5
_DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) InterviewBuddy-Ingest/5.2",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

PLATFORM_META: dict[str, dict[str, Any]] = {
    "github": {
        "label_zh": "GitHub",
        "category": "code_repo",
        "guidance_zh": "若是私有仓库或触发限流，请在设置页配置 GitHub Token，或打包项目源码 ZIP 零落盘上传。",
        "fallback_actions": ["configure_token", "upload_zip", "paste_text"],
    },
    "gitcode": {
        "label_zh": "GitCode",
        "category": "code_repo",
        "guidance_zh": "若是私有仓库或触发限流，请在设置页配置 GitCode Token，或上传代码 ZIP 包。",
        "fallback_actions": ["configure_token", "upload_zip", "paste_text"],
    },
    "gitee": {
        "label_zh": "Gitee 码云",
        "category": "code_repo",
        "guidance_zh": "若是私有仓库，请上传项目代码 ZIP 包，或直接复制 README 与核心架构描述粘贴导入。",
        "fallback_actions": ["upload_zip", "paste_text"],
    },
    "gitlab": {
        "label_zh": "GitLab",
        "category": "code_repo",
        "guidance_zh": "若是私有 GitLab 仓库，请上传代码 ZIP 包或粘贴 README/项目架构说明。",
        "fallback_actions": ["upload_zip", "paste_text"],
    },
    "bitbucket": {
        "label_zh": "Bitbucket",
        "category": "code_repo",
        "guidance_zh": "若是私有 Bitbucket 仓库，请上传代码 ZIP 包或粘贴项目介绍文本。",
        "fallback_actions": ["upload_zip", "paste_text"],
    },
    "linkedin": {
        "label_zh": "LinkedIn",
        "category": "recruitment",
        "guidance_zh": "LinkedIn 个人页默认受登录墙与反爬保护（HTTP 999）。请在 LinkedIn 个人主页点击「更多 -> 保存为 PDF」导出后直接上传，或直接复制工作/项目经历文本粘贴导入（支持自动拆分多个项目）。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "zhipin": {
        "label_zh": "Boss直聘",
        "category": "recruitment",
        "guidance_zh": "Boss直聘在线简历受登录态与安全验证保护。请在 Boss直聘导出「附件简历 PDF/Word」拖入上传，或直接复制项目经历文本粘贴导入（支持一次拆分多个项目）。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "liepin": {
        "label_zh": "猎聘",
        "category": "recruitment",
        "guidance_zh": "猎聘简历页需要本人登录态。请从猎聘导出 PDF/DOCX 简历直接上传，或复制项目经历文本粘贴导入。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "maimai": {
        "label_zh": "脉脉",
        "category": "recruitment",
        "guidance_zh": "脉脉个人档案受登录态限制。请复制你在脉脉中的职业与项目经历文本粘贴导入，或上传本地简历 PDF/DOCX。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "lagou": {
        "label_zh": "拉勾",
        "category": "recruitment",
        "guidance_zh": "拉勾简历页受登录墙限制。请导出 PDF/DOCX 简历上传，或直接复制项目经历文本粘贴导入。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "zhaopin": {
        "label_zh": "智联招聘",
        "category": "recruitment",
        "guidance_zh": "智联招聘简历页需登录后访问。请导出 Word/PDF 简历上传，或直接粘贴项目经历文本导入。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "51job": {
        "label_zh": "前程无忧",
        "category": "recruitment",
        "guidance_zh": "前程无忧（51job）简历页受登录与风控限制。请导出简历 PDF/DOCX 上传，或复制项目经历文本粘贴导入。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "nowcoder": {
        "label_zh": "牛客",
        "category": "recruitment",
        "guidance_zh": "若该牛客页面需要登录才能查看完整内容，请直接复制页面正文粘贴导入，或上传导出的简历文件。",
        "fallback_actions": ["paste_text", "upload_resume"],
    },
    "juejin": {"label_zh": "掘金", "category": "showcase", "guidance_zh": "若文章抓取不完整，可直接复制正文粘贴导入。", "fallback_actions": ["paste_text"]},
    "csdn": {"label_zh": "CSDN", "category": "showcase", "guidance_zh": "若博客受登录拦截，可直接复制项目介绍正文粘贴导入。", "fallback_actions": ["paste_text"]},
    "zhihu": {"label_zh": "知乎", "category": "showcase", "guidance_zh": "知乎部分专栏需登录查看，可直接复制正文粘贴导入。", "fallback_actions": ["paste_text"]},
    "yuque": {"label_zh": "语雀", "category": "showcase", "guidance_zh": "若语雀文档非公开，请导出 Markdown/PDF 上传或复制粘贴。", "fallback_actions": ["paste_text", "upload_resume"]},
    "notion": {"label_zh": "Notion", "category": "showcase", "guidance_zh": "请确认页面已开启 Public Web 发布，或导出 Markdown/PDF 上传。", "fallback_actions": ["paste_text", "upload_resume"]},
    "feishu": {"label_zh": "飞书文档", "category": "showcase", "guidance_zh": "飞书内部文档无法公开访问，请导出 PDF/DOCX/Markdown 上传或直接粘贴文本。", "fallback_actions": ["paste_text", "upload_resume"]},
    "portfolio": {"label_zh": "作品集 / 网页", "category": "showcase", "guidance_zh": "若站点为纯前端渲染或无法直连，请直接粘贴项目介绍或上传 Markdown/PDF。", "fallback_actions": ["paste_text", "upload_resume"]},
    "resume": {"label_zh": "简历文档", "category": "recruitment", "guidance_zh": "支持 PDF/DOCX/HTML/Markdown/JSON Resume 零落盘解析。", "fallback_actions": ["upload_resume", "paste_text"]},
    "pasted_text": {"label_zh": "文本导入", "category": "recruitment", "guidance_zh": "支持直接粘贴项目或简历经历并自动拆分多个项目。", "fallback_actions": ["paste_text"]},
}

_HOST_PROVIDER_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("github.com",), "github"),
    (("gitcode.com",), "gitcode"),
    (("gitee.com",), "gitee"),
    (("gitlab.com",), "gitlab"),
    (("bitbucket.org",), "bitbucket"),
    (("linkedin.com", "lnkd.in"), "linkedin"),
    (("zhipin.com",), "zhipin"),
    (("liepin.com",), "liepin"),
    (("maimai.cn",), "maimai"),
    (("lagou.com",), "lagou"),
    (("zhaopin.com",), "zhaopin"),
    (("51job.com",), "51job"),
    (("nowcoder.com",), "nowcoder"),
    (("juejin.cn",), "juejin"),
    (("csdn.net",), "csdn"),
    (("zhihu.com",), "zhihu"),
    (("yuque.com",), "yuque"),
    (("notion.so", "notion.site"), "notion"),
    (("feishu.cn", "larkoffice.com"), "feishu"),
)


@dataclass
class FetchOutcome:
    ok: bool
    status_code: int = 0
    final_url: str = ""
    content_type: str = ""
    body: str = ""
    error_kind: str = ""
    error_detail: str = ""


def _host_matches(host: str, suffix: str) -> bool:
    return host == suffix or host.endswith("." + suffix)


def normalize_project_url_or_repo(raw: str) -> str:
    val = (raw or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", val):
        return f"https://github.com/{val}"
    return val


def classify_project_source_url(url: str) -> dict[str, Any]:
    """Validate external http/https project URL against SSRF rules and classify platform/provider."""
    raw = normalize_project_url_or_repo(url)
    if not raw or len(raw) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in raw) or "\\" in raw:
        raise ValueError("Invalid project URL")
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise ValueError("Only public http/https URLs without credentials are allowed")
    host = parts.hostname.lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal")):
        raise ValueError("Local or internal hostnames are not allowed")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    origin_url = f"{parts.scheme}://{host}" + (f":{port}" if parts.port else "")
    try:
        endpoint = parse_endpoint(origin_url)
    except OutboundPolicyError as exc:
        raise ValueError("Unsafe or malformed URL host") from exc
    policy = ModelOutboundPolicy(frozenset())
    try:
        policy.check_address(endpoint.origin, ipaddress.ip_address(host))
    except ValueError:
        pass
    except OutboundPolicyError as exc:
        raise ValueError("Private, loopback, or metadata IP addresses are blocked") from exc

    provider = "portfolio"
    for suffixes, key in _HOST_PROVIDER_RULES:
        if any(_host_matches(host, s) for s in suffixes):
            provider = key
            break

    segs = [s for s in parts.path.strip("/").split("/") if s]
    owner, repo, branch = "", "", ""
    meta = PLATFORM_META[provider]
    category = str(meta["category"])

    if provider in ("github", "gitee", "gitcode", "bitbucket"):
        if len(segs) >= 2 and segs[0].lower() not in ("orgs", "topics", "search", "explore", "settings", "login", "signup"):
            owner = segs[0]
            repo = segs[1].removesuffix(".git")
            if len(segs) >= 4 and segs[2] in ("tree", "blob", "src"):
                branch = segs[3]
        elif len(segs) == 1 and segs[0].lower() not in ("explore", "search", "login", "signup", "topics"):
            owner = segs[0]
            category = "code_profile"
    elif provider == "gitlab":
        clean_segs = list(segs)
        if "-" in clean_segs:
            dash_idx = clean_segs.index("-")
            tail = clean_segs[dash_idx + 1 :]
            if len(tail) >= 2 and tail[0] in ("tree", "blob"):
                branch = tail[1]
            clean_segs = clean_segs[:dash_idx]
        if len(clean_segs) >= 2:
            repo = clean_segs[-1].removesuffix(".git")
            owner = "/".join(clean_segs[:-1])
        elif len(clean_segs) == 1:
            owner = clean_segs[0]
            category = "code_profile"
    elif provider == "linkedin":
        owner = segs[1] if len(segs) >= 2 and segs[0] == "in" else (segs[0] if segs else "")

    return {
        "url": raw,
        "origin_url": origin_url,
        "endpoint": endpoint,
        "host": host,
        "provider": provider,
        "platform_label": meta["label_zh"],
        "category": category,
        "owner": owner,
        "repo": repo,
        "branch": branch,
    }


async def _vet_url_hop(url: str, *, timeout: float = 4.0) -> str:
    parsed = classify_project_source_url(url)
    await vetted_target(parsed["endpoint"], ModelOutboundPolicy(frozenset()), timeout=timeout)
    return parsed["url"]


async def safe_fetch_external_url(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 8.0,
    max_redirects: int = MAX_REDIRECTS,
    max_bytes: int = MAX_REMOTE_BYTES,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FetchOutcome:
    """Fetch external URL with per-hop SSRF validation (safe redirect following)."""
    current_url = url
    req_headers = {**_DEFAULT_HEADERS, **(headers or {})}
    client_kwargs: dict[str, Any] = {"timeout": timeout, "follow_redirects": False}
    if transport is not None:
        client_kwargs["transport"] = transport
    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            for _ in range(max_redirects + 1):
                try:
                    current_url = await _vet_url_hop(current_url, timeout=min(4.0, timeout))
                except (ValueError, OutboundPolicyError) as exc:
                    return FetchOutcome(ok=False, final_url=current_url, error_kind="ssrf_blocked", error_detail=str(exc))
                resp = await client.get(current_url, headers=req_headers)
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location") or ""
                    if not loc:
                        break
                    current_url = urljoin(current_url, loc.strip())
                    continue
                ctype = (resp.headers.get("content-type") or "").lower()
                raw_bytes = resp.content[:max_bytes]
                text = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
                return FetchOutcome(
                    ok=200 <= resp.status_code < 300,
                    status_code=resp.status_code,
                    final_url=current_url,
                    content_type=ctype,
                    body=text,
                    error_kind="" if 200 <= resp.status_code < 300 else f"http_{resp.status_code}",
                )
        return FetchOutcome(ok=False, final_url=current_url, error_kind="too_many_redirects", error_detail="Too many redirects")
    except httpx.TimeoutException:
        return FetchOutcome(ok=False, final_url=current_url, error_kind="timeout", error_detail="Request timed out")
    except Exception as exc:
        logger.debug("safe_fetch_external_url failed url=%s err=%s", current_url, exc)
        return FetchOutcome(ok=False, final_url=current_url, error_kind="network_error", error_detail=type(exc).__name__)


async def _resolve_github_token(
    *,
    workspace_id: int | None = None,
    account_id: int | None = None,
    is_owner: bool = False,
) -> str:
    try:
        if workspace_id is not None or account_id is not None:
            from app.domains.config_control.github_access import resolve_scoped_github_token

            tok, _src, _meta = await resolve_scoped_github_token(
                workspace_id=workspace_id,
                account_id=account_id,
                is_owner=is_owner,
            )
            if tok:
                return tok
        from app.platform.repos.github_write import get_github_token
        return (await get_github_token() or "").strip()
    except Exception:
        return ""


async def _resolve_gitcode_token() -> str:
    try:
        from app.platform.repos.gitcode_read import get_gitcode_token
        return (await get_gitcode_token() or "").strip()
    except Exception:
        return ""


def _decode_b64_text(raw: str, max_chars: int = 8000) -> str:
    try:
        return base64.b64decode(raw).decode("utf-8", errors="replace")[:max_chars]
    except Exception:
        return ""


async def fetch_external_source_bundle(
    parsed: dict[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    workspace_id: int | None = None,
    account_id: int | None = None,
    is_owner: bool = False,
) -> dict[str, Any]:
    """Fetch structured source content across code hosts, recruitment sites, and portfolios."""
    provider = parsed["provider"]
    if provider == "github":
        return await _fetch_github_bundle(
            parsed,
            transport=transport,
            workspace_id=workspace_id,
            account_id=account_id,
            is_owner=is_owner,
        )
    if provider == "gitee":
        return await _fetch_gitee_bundle(parsed, transport=transport)
    if provider == "gitlab":
        return await _fetch_gitlab_bundle(parsed, transport=transport)
    if provider == "gitcode":
        return await _fetch_gitcode_bundle(parsed, transport=transport)
    if provider == "bitbucket":
        return await _fetch_bitbucket_bundle(parsed, transport=transport)
    return await _fetch_webpage_bundle(parsed, transport=transport)


__all__ = [
    "FetchOutcome",
    "MAX_MULTI_PROJECTS",
    "MAX_REDIRECTS",
    "MAX_REMOTE_BYTES",
    "PLATFORM_META",
    "_clean_project_heading",
    "_decode_b64_text",
    "_failed_bundle",
    "_fetch_bitbucket_bundle",
    "_fetch_gitcode_bundle",
    "_fetch_gitee_bundle",
    "_fetch_github_bundle",
    "_fetch_gitlab_bundle",
    "_fetch_webpage_bundle",
    "_resolve_gitcode_token",
    "_resolve_github_token",
    "_split_project_blocks",
    "_vet_url_hop",
    "classify_project_source_url",
    "detect_blocked_page",
    "enrich_multi_projects_with_llm",
    "extract_projects_from_text",
    "extract_structured_html",
    "fetch_external_source_bundle",
    "format_json_resume_to_text",
    "normalize_project_url_or_repo",
    "safe_fetch_external_url",
]

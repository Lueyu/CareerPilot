"""Multi-source project ingestion engine.

Supports:
1. Code hosts via structured public/authenticated APIs:
   GitHub (repo + branch + user profile), GitCode, Gitee, GitLab (nested groups), Bitbucket.
2. Recruitment & career profile platforms with honest auth-wall / anti-bot detection:
   LinkedIn, Boss直聘 (zhipin), 猎聘 (liepin), 脉脉 (maimai), 拉勾 (lagou),
   智联招聘 (zhaopin), 前程无忧 (51job), 牛客 (nowcoder).
3. Public showcase / tech blog / portfolio pages:
   掘金, CSDN, 知乎, 语雀, Notion, 飞书公开页, personal websites (*.github.io etc.).
4. Pasted text & multi-project resume splitting (Chinese/English resumes & JSON Resume).

All external requests validate every redirect hop against `ModelOutboundPolicy` + `vetted_target`.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import html
import ipaddress
import json
import logging
import re
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import httpx

from app.domains.project.sources import is_safe_source_path, redact_source
from app.platform.security.outbound import ModelOutboundPolicy, OutboundPolicyError, parse_endpoint, vetted_target

logger = logging.getLogger(__name__)

MAX_REMOTE_BYTES = 512 * 1024
MAX_REDIRECTS = 5
MAX_MULTI_PROJECTS = 6
_MANIFEST_CANDIDATES = ("package.json", "pyproject.toml", "requirements.txt", "go.mod", "Cargo.toml", "pom.xml")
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

_AUTH_URL_RE = re.compile(r"/(?:authwall|login|signin|sign-in|passport|uas/login|user/login|verify|captcha)\b", re.I)
_AUTH_BODY_RE = re.compile(
    r"(__zp_stoken__|authwall|sign\s+in\s+to\s+view|join\s+linkedin|扫码登录|请先登录|登录查看|安全验证|人机验证|verify\s+you\s+are\s+human|access\s+denied|cf-browser-verification)",
    re.I,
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


async def _resolve_github_token() -> str:
    try:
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


async def _fetch_github_bundle(parsed: dict[str, Any], *, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    token = await _resolve_github_token()
    gh_headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        gh_headers["Authorization"] = f"Bearer {token}"

    if parsed["category"] == "code_profile" and owner and not repo:
        user_out = await safe_fetch_external_url(f"https://api.github.com/users/{quote(owner, safe='')}", headers=gh_headers, transport=transport)
        repos_out = await safe_fetch_external_url(
            f"https://api.github.com/users/{quote(owner, safe='')}/repos?sort=updated&per_page=8",
            headers=gh_headers,
            transport=transport,
        )
        if not user_out.ok:
            status = "not_found" if user_out.status_code == 404 else ("auth_required" if user_out.status_code in (401, 403) else "fetch_failed")
            return _failed_bundle(parsed, status, f"GitHub 用户主页拉取失败（HTTP {user_out.status_code or user_out.error_kind}）")
        user_data = json.loads(user_out.body or "{}")
        repo_list = json.loads(repos_out.body or "[]") if repos_out.ok else []
        lines = [f"# {user_data.get('name') or owner} (GitHub 主页)"]
        if user_data.get("bio"):
            lines.append(str(user_data["bio"]))
        repo_summaries = []
        for r in repo_list[:8]:
            if not isinstance(r, dict):
                continue
            rname = str(r.get("full_name") or r.get("name") or "")
            rdesc = str(r.get("description") or "").strip()
            rlang = str(r.get("language") or "").strip()
            lines.append(f"- {rname} ({rlang}): {rdesc}" if rlang else f"- {rname}: {rdesc}")
            repo_summaries.append({"full_name": rname, "url": r.get("html_url"), "language": rlang, "description": rdesc[:200], "stars": r.get("stargazers_count", 0)})
        return {
            "fetch_status": "live", "fetch_mode": "live", "text": "\n".join(lines),
            "file_tree": [], "stack_hints": [r["language"] for r in repo_summaries if r.get("language")],
            "name_hint": user_data.get("name") or f"{owner} GitHub", "default_branch": "",
            "extra_meta": {"github_profile_repos": repo_summaries},
            "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
        }

    base = f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    meta_out = await safe_fetch_external_url(base, headers=gh_headers, transport=transport)
    if not meta_out.ok:
        if meta_out.status_code == 404:
            return _failed_bundle(parsed, "not_found", "GitHub 返回 404（仓库不存在或为私有仓库且未配置有效 GitHub Token）")
        if meta_out.status_code in (401, 403):
            return _failed_bundle(parsed, "auth_required", f"GitHub 返回 HTTP {meta_out.status_code}（需要 GitHub Token 或触发匿名限流）")
        return _failed_bundle(parsed, "fetch_failed", f"GitHub 连接失败（{meta_out.error_kind or meta_out.status_code}）")

    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "main")
    ref_qs = f"?ref={quote(def_branch, safe='')}" if def_branch else ""
    readme_out = await safe_fetch_external_url(f"{base}/readme{ref_qs}", headers={**gh_headers, "Accept": "application/vnd.github.raw+json"}, transport=transport)
    langs_out = await safe_fetch_external_url(f"{base}/languages", headers=gh_headers, transport=transport)
    tree_out = await safe_fetch_external_url(f"{base}/git/trees/{quote(def_branch, safe='')}?recursive=1", headers=gh_headers, transport=transport)

    file_tree: list[str] = []
    if tree_out.ok:
        try:
            for item in (json.loads(tree_out.body or "{}").get("tree") or []):
                if item.get("type") == "blob" and is_safe_source_path(str(item.get("path") or "")):
                    file_tree.append(str(item["path"]))
                    if len(file_tree) >= 80:
                        break
        except Exception:
            pass

    manifest_excerpt = ""
    manifest_target = next((m for m in _MANIFEST_CANDIDATES if m in file_tree), None)
    if manifest_target:
        m_out = await safe_fetch_external_url(f"{base}/contents/{quote(manifest_target, safe='/')}{ref_qs}", headers=gh_headers, transport=transport)
        if m_out.ok:
            try:
                md = json.loads(m_out.body or "{}")
                if md.get("encoding") == "base64" and md.get("content"):
                    manifest_excerpt = redact_source(_decode_b64_text(md["content"], 3000))
            except Exception:
                pass

    langs: list[str] = []
    if langs_out.ok:
        try:
            langs = list((json.loads(langs_out.body or "{}")).keys())[:6]
        except Exception:
            pass
    if meta.get("language") and meta["language"] not in langs:
        langs.insert(0, str(meta["language"]))

    parts = [f"# {meta.get('name') or repo}"]
    if meta.get("description"):
        parts.append(str(meta["description"]).strip())
    if langs:
        parts.append(f"Primary languages: {', '.join(langs)}")
    if meta.get("topics"):
        parts.append(f"Topics: {', '.join(str(t) for t in meta['topics'][:12])}")
    if readme_out.ok and readme_out.body.strip():
        parts.append("\n## README\n" + redact_source(readme_out.body.strip()[:10000]))
    if manifest_excerpt:
        parts.append(f"\n--- FILE: {manifest_target} ---\n{manifest_excerpt}")

    return {
        "fetch_status": "live", "fetch_mode": "live", "text": "\n\n".join(parts),
        "file_tree": file_tree, "stack_hints": langs, "name_hint": str(meta.get("name") or repo),
        "default_branch": def_branch,
        "extra_meta": {"stars": meta.get("stargazers_count"), "default_branch": def_branch, "languages": langs},
        "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
    }


async def _fetch_gitee_bundle(parsed: dict[str, Any], *, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    if not (owner and repo):
        return await _fetch_webpage_bundle(parsed, transport=transport)
    base = f"https://gitee.com/api/v5/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    meta_out = await safe_fetch_external_url(base, headers={"Accept": "application/json"}, transport=transport)
    if not meta_out.ok:
        status = "not_found" if meta_out.status_code == 404 else ("auth_required" if meta_out.status_code in (401, 403) else "fetch_failed")
        return _failed_bundle(parsed, status, f"Gitee API 返回 HTTP {meta_out.status_code or meta_out.error_kind}")
    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "master")
    rm_out = await safe_fetch_external_url(f"{base}/readme?ref={quote(def_branch, safe='')}", headers={"Accept": "application/json"}, transport=transport)
    readme = ""
    if rm_out.ok:
        try:
            rm_data = json.loads(rm_out.body or "{}")
            readme = _decode_b64_text(rm_data.get("content") or "", 10000)
        except Exception:
            readme = rm_out.body[:8000]
    parts = [f"# {meta.get('name') or repo}", str(meta.get("description") or "").strip()]
    if meta.get("language"):
        parts.append(f"Primary language: {meta['language']}")
    if readme:
        parts.append("\n## README\n" + redact_source(readme))
    return {
        "fetch_status": "live", "fetch_mode": "live", "text": "\n\n".join(p for p in parts if p),
        "file_tree": [], "stack_hints": [str(meta["language"])] if meta.get("language") else [],
        "name_hint": str(meta.get("name") or repo), "default_branch": def_branch,
        "extra_meta": {"stars": meta.get("stargazers_count"), "default_branch": def_branch},
        "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
    }


async def _fetch_gitlab_bundle(parsed: dict[str, Any], *, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    if not (owner and repo):
        return await _fetch_webpage_bundle(parsed, transport=transport)
    proj_path = quote(f"{owner}/{repo}", safe="")
    base = f"https://gitlab.com/api/v4/projects/{proj_path}"
    meta_out = await safe_fetch_external_url(base, headers={"Accept": "application/json"}, transport=transport)
    if not meta_out.ok:
        status = "not_found" if meta_out.status_code == 404 else ("auth_required" if meta_out.status_code in (401, 403) else "fetch_failed")
        return _failed_bundle(parsed, status, f"GitLab API 返回 HTTP {meta_out.status_code or meta_out.error_kind}")
    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "main")
    langs_out = await safe_fetch_external_url(f"{base}/languages", headers={"Accept": "application/json"}, transport=transport)
    rm_out = await safe_fetch_external_url(
        f"{base}/repository/files/{quote('README.md', safe='')}/raw?ref={quote(def_branch, safe='')}",
        headers={"Accept": "text/plain"},
        transport=transport,
    )
    langs = list(json.loads(langs_out.body or "{}").keys())[:6] if langs_out.ok else []
    parts = [f"# {meta.get('name') or repo}", str(meta.get("description") or "").strip()]
    if langs:
        parts.append(f"Primary languages: {', '.join(langs)}")
    if meta.get("topics"):
        parts.append(f"Topics: {', '.join(str(t) for t in meta['topics'][:10])}")
    if rm_out.ok and rm_out.body.strip():
        parts.append("\n## README\n" + redact_source(rm_out.body.strip()[:10000]))
    return {
        "fetch_status": "live", "fetch_mode": "live", "text": "\n\n".join(p for p in parts if p),
        "file_tree": [], "stack_hints": langs, "name_hint": str(meta.get("name") or repo),
        "default_branch": def_branch, "extra_meta": {"stars": meta.get("star_count"), "default_branch": def_branch, "languages": langs},
        "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
    }


async def _fetch_gitcode_bundle(parsed: dict[str, Any], *, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    if not (owner and repo):
        return await _fetch_webpage_bundle(parsed, transport=transport)
    token = await _resolve_gitcode_token()
    gc_headers = {"Accept": "application/json"}
    if token:
        gc_headers["PRIVATE-TOKEN"] = token
    base = f"https://gitcode.com/api/v5/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    meta_out = await safe_fetch_external_url(base, headers=gc_headers, transport=transport)
    if not meta_out.ok:
        status = "not_found" if meta_out.status_code == 404 else ("auth_required" if meta_out.status_code in (401, 403) else "fetch_failed")
        return _failed_bundle(parsed, status, f"GitCode API 返回 HTTP {meta_out.status_code or meta_out.error_kind}")
    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "master")
    rm_out = await safe_fetch_external_url(
        f"https://raw.gitcode.com/{quote(owner, safe='')}/{quote(repo, safe='')}/raw/{quote(def_branch, safe='')}/README.md",
        headers={"Accept": "text/plain"},
        transport=transport,
    )
    parts = [f"# {meta.get('name') or repo}", str(meta.get("description") or "").strip()]
    if meta.get("language"):
        parts.append(f"Primary language: {meta['language']}")
    if rm_out.ok and rm_out.body.strip():
        parts.append("\n## README\n" + redact_source(rm_out.body.strip()[:10000]))
    return {
        "fetch_status": "live", "fetch_mode": "live", "text": "\n\n".join(p for p in parts if p),
        "file_tree": [], "stack_hints": [str(meta["language"])] if meta.get("language") else [],
        "name_hint": str(meta.get("name") or repo), "default_branch": def_branch,
        "extra_meta": {"stars": meta.get("stargazers_count"), "default_branch": def_branch},
        "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
    }


async def _fetch_bitbucket_bundle(parsed: dict[str, Any], *, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    owner, repo = parsed["owner"], parsed["repo"]
    if not (owner and repo):
        return await _fetch_webpage_bundle(parsed, transport=transport)
    out = await safe_fetch_external_url(
        f"https://api.bitbucket.org/2.0/repositories/{quote(owner, safe='')}/{quote(repo, safe='')}",
        headers={"Accept": "application/json"},
        transport=transport,
    )
    if not out.ok:
        status = "not_found" if out.status_code == 404 else ("auth_required" if out.status_code in (401, 403) else "fetch_failed")
        return _failed_bundle(parsed, status, f"Bitbucket API 返回 HTTP {out.status_code or out.error_kind}")
    meta = json.loads(out.body or "{}")
    def_branch = (meta.get("mainbranch") or {}).get("name") or "main"
    parts = [f"# {meta.get('name') or repo}", str(meta.get("description") or "").strip()]
    if meta.get("language"):
        parts.append(f"Primary language: {meta['language']}")
    return {
        "fetch_status": "live", "fetch_mode": "live", "text": "\n\n".join(p for p in parts if p),
        "file_tree": [], "stack_hints": [str(meta["language"])] if meta.get("language") else [],
        "name_hint": str(meta.get("name") or repo), "default_branch": def_branch,
        "extra_meta": {"default_branch": def_branch},
        "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
    }


def extract_structured_html(raw_html: str) -> tuple[str, str]:
    """Extract clean title + main structured text (JSON-LD, OpenGraph, <article>/<main>, body)."""
    if not raw_html:
        return "", ""
    raw_html = re.sub(r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>", " ", raw_html)
    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw_html)
    og_title_m = re.search(r'(?is)<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', raw_html)
    og_desc_m = re.search(r'(?is)<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']', raw_html)
    meta_desc_m = re.search(r'(?is)<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', raw_html)

    title = html.unescape((og_title_m.group(1) if og_title_m else (title_m.group(1) if title_m else ""))).strip()
    title = re.sub(r"\s+", " ", title)[:120]

    parts: list[str] = []
    if title:
        parts.append(f"# {title}")
    for m in (og_desc_m, meta_desc_m):
        if m:
            d = html.unescape(m.group(1)).strip()
            if d and d not in parts:
                parts.append(d)

    for ld_m in re.finditer(r'(?is)<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', raw_html):
        try:
            ld = json.loads(ld_m.group(1).strip())
            items = ld if isinstance(ld, list) else [ld]
            for obj in items[:4]:
                if not isinstance(obj, dict):
                    continue
                for k in ("name", "headline", "jobTitle", "description", "skills"):
                    v = obj.get(k)
                    if isinstance(v, str) and v.strip():
                        parts.append(v.strip()[:1200])
                    elif isinstance(v, list):
                        parts.append(", ".join(str(x) for x in v[:12]))
        except Exception:
            continue

    cleaned = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", raw_html)
    main_m = re.search(r"(?is)<(?:article|main)[^>]*>(.*?)</(?:article|main)>", cleaned)
    focus = main_m.group(1) if main_m and len(main_m.group(1)) > 160 else cleaned
    body = html.unescape(re.sub(r"(?is)<[^>]+>", "\n", focus))
    body = re.sub(r"[ \t]+", " ", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if body:
        parts.append(body)
    return title, "\n\n".join(parts).strip()[:24000]


def detect_blocked_page(
    status_code: int,
    final_url: str,
    raw_body: str,
    extracted_text: str,
    provider: str,
) -> tuple[str | None, str]:
    """Detect login walls, HTTP 999 / 403 / 401, WAF anti-bot shells, and 404s honestly."""
    label = PLATFORM_META.get(provider, PLATFORM_META["portfolio"])["label_zh"]
    if status_code == 999:
        return "anti_bot_blocked", f"{label} 返回 HTTP 999（反爬/登录拦截），无法直接联网抓取正文。"
    if status_code in (401, 403):
        return "auth_required", f"{label} 返回 HTTP {status_code}（需要登录或访问受限）。"
    if status_code == 429:
        return "anti_bot_blocked", f"{label} 触发访问限流（HTTP 429）。"
    if status_code == 404:
        return "not_found", f"{label} 页面不存在（HTTP 404）。"
    if _AUTH_URL_RE.search(final_url or ""):
        return "auth_required", f"{label} 重定向至登录/验证页，未返回公开项目正文。"
    body_probe = f"{raw_body[:4000]}\n{extracted_text[:1000]}"
    if _AUTH_BODY_RE.search(body_probe) and len(extracted_text.strip()) < 900:
        kind = "anti_bot_blocked" if re.search(r"__zp_stoken__|captcha|安全验证|人机验证|cf-browser", body_probe, re.I) else "auth_required"
        return kind, f"{label} 页面触发了登录墙或安全验证，未返回公开项目内容。"
    if len(extracted_text.strip()) < 60:
        return "fetch_failed", f"{label} 页面未提取到有效正文（可能为纯客户端登录态渲染）。"
    return None, ""


def _failed_bundle(parsed: dict[str, Any], fetch_status: str, warning: str) -> dict[str, Any]:
    meta = PLATFORM_META.get(parsed["provider"], PLATFORM_META["portfolio"])
    return {
        "fetch_status": fetch_status,
        "fetch_mode": "fallback_offline",
        "text": "",
        "file_tree": [],
        "stack_hints": [],
        "name_hint": parsed["repo"] or parsed["owner"] or meta["label_zh"],
        "default_branch": parsed.get("branch") or "",
        "extra_meta": {},
        "fetch_warning": warning,
        "platform_guidance": meta["guidance_zh"],
        "fallback_actions": list(meta["fallback_actions"]),
        "needs_manual_supplement": True,
    }


async def _fetch_webpage_bundle(parsed: dict[str, Any], *, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    out = await safe_fetch_external_url(parsed["url"], transport=transport)
    if out.error_kind == "ssrf_blocked":
        raise ValueError(f"Blocked external URL: {out.error_detail}")
    if out.status_code == 0 and not out.ok:
        return _failed_bundle(parsed, "fetch_failed", f"无法连接 {parsed['platform_label']}（{out.error_kind}）。")
    is_html = "html" in out.content_type or "<html" in out.body[:500].lower() or "<!doctype" in out.body[:500].lower()
    title, extracted = extract_structured_html(out.body) if is_html else ("", out.body[:24000])
    blocked_status, blocked_msg = detect_blocked_page(out.status_code, out.final_url, out.body, extracted, parsed["provider"])
    if blocked_status is not None:
        return _failed_bundle(parsed, blocked_status, blocked_msg)
    return {
        "fetch_status": "live", "fetch_mode": "live", "text": extracted,
        "file_tree": [], "stack_hints": [], "name_hint": title or parsed["owner"] or parsed["host"],
        "default_branch": "", "extra_meta": {"final_url": out.final_url},
        "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
    }


async def fetch_external_source_bundle(
    parsed: dict[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Fetch structured source content across code hosts, recruitment sites, and portfolios."""
    provider = parsed["provider"]
    if provider == "github":
        return await _fetch_github_bundle(parsed, transport=transport)
    if provider == "gitee":
        return await _fetch_gitee_bundle(parsed, transport=transport)
    if provider == "gitlab":
        return await _fetch_gitlab_bundle(parsed, transport=transport)
    if provider == "gitcode":
        return await _fetch_gitcode_bundle(parsed, transport=transport)
    if provider == "bitbucket":
        return await _fetch_bitbucket_bundle(parsed, transport=transport)
    return await _fetch_webpage_bundle(parsed, transport=transport)


_PROJ_HEADER_RE = re.compile(
    r"(?m)^(?:"
    r"\s*#{2,3}\s+(?P<md>[^\n]{2,90})"
    r"|\s*(?:项目\s*[一二三四五六七八九十\d]+[：:、.\s]+)(?P<cn>[^\n]{2,90})"
    r"|\s*(?:\d{1,2}[.、)）]\s+)(?P<num>[^\n]{4,90})"
    r"|\s*(?:Project\s*\d*[：:.\-\s]+)(?P<en>[^\n]{2,90})"
    r")$"
)
_SECTION_NOISE_RE = re.compile(
    r"^(?:项目经历|工作经历|教育背景|个人简介|专业技能|自我评价|获奖情况|projects?|experience|education|skills?)$",
    re.I,
)


def _clean_project_heading(raw: str) -> str:
    cleaned = re.sub(r"[（(]\s*(?:19|20)\d{2}[^)）]{0,30}[)）]", "", raw)
    cleaned = re.sub(r"\s*(?:19|20)\d{2}[./-]\d{1,2}\s*[-~—至]+\s*(?:(?:19|20)\d{2}[./-]\d{1,2}|至今|present|now)\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"[`*#]", "", cleaned).strip(" ：:|-—•")
    return cleaned[:120]


def _split_project_blocks(raw_text: str) -> list[tuple[str, str]]:
    text = (raw_text or "").strip()
    if not text:
        return []
    matches = []
    for m in _PROJ_HEADER_RE.finditer(text):
        title = _clean_project_heading(m.group("md") or m.group("cn") or m.group("num") or m.group("en") or "")
        if not title or len(title) < 2 or _SECTION_NOISE_RE.match(title):
            continue
        if re.match(r"^(?:角色|职责|核心职责|项目背景|背景|技术栈|项目成果|成果|难点|亮点|方案|role|tech|stack|result)[：:]", title, re.I):
            continue
        matches.append((m.start(), m.end(), title))
    if len(matches) < 2:
        return [("", text)]
    blocks: list[tuple[str, str]] = []
    for idx, (start, _end, title) in enumerate(matches[:MAX_MULTI_PROJECTS]):
        nxt = matches[idx + 1][0] if idx + 1 < len(matches) else len(text)
        body = text[start:nxt].strip()
        if len(body) >= 35:
            blocks.append((title, body))
    return blocks if len(blocks) >= 2 else [("", text)]


def extract_projects_from_text(
    raw_text: str,
    *,
    source_platform: str = "pasted_text",
    role_hint: str | None = None,
    name_override: str | None = None,
    source_url: str | None = None,
    split_multiple: bool = True,
) -> list[dict[str, Any]]:
    """Extract 1..N structured project dossiers from pasted text or uploaded resume text."""
    from app.domains.project.ephemeral_scanner import _distill_dossier, _infer_project_name

    clean_text = (raw_text or "").strip()
    if len(clean_text) < 20:
        raise ValueError("请提供至少 20 字的项目或简历描述文本")

    platform = source_platform if source_platform in PLATFORM_META else "pasted_text"
    meta = PLATFORM_META[platform]
    blocks = _split_project_blocks(clean_text) if (split_multiple and not (name_override or "").strip()) else [((name_override or "").strip(), clean_text)]

    dossiers: list[dict[str, Any]] = []
    for idx, (heading, body) in enumerate(blocks[:MAX_MULTI_PROJECTS]):
        inferred = heading or (name_override or "").strip() or _infer_project_name(f"{platform}.txt", body, [])
        if not inferred or _SECTION_NOISE_RE.match(inferred):
            inferred = f"{meta['label_zh']}项目 {idx + 1}" if len(blocks) > 1 else f"{meta['label_zh']}项目"
        role_m = re.search(r"(?:角色|职位|担任|role)\s*[：:]\s*([^\n]{2,60})", body, re.I)
        eff_role = (role_m.group(1).strip() if role_m else None) or role_hint
        dossier = _distill_dossier(
            name=inferred,
            text=body,
            file_tree=[],
            source_kind="text_import",
            file_kind=platform,
            role_hint=eff_role,
            extra={
                "provider": platform,
                "platform_label": meta["label_zh"],
                "category": meta["category"],
                "repo_url": source_url or "",
                "owner": "",
                "repo": "",
                "fetch_status": "live",
                "fetch_mode": "pasted_text",
                "fetch_warning": "",
                "platform_guidance": "",
                "fallback_actions": [],
                "needs_manual_supplement": False,
                "raw_excerpt": body[:6000],
            },
        )
        dossiers.append(dossier)
    return dossiers


def format_json_resume_to_text(raw_json_text: str) -> str:
    """Convert JSON Resume (or LinkedIn-exported JSON) into clean project sections."""
    try:
        data = json.loads(raw_json_text)
    except Exception:
        return raw_json_text[:24000]
    if not isinstance(data, dict):
        return raw_json_text[:24000]
    sections: list[str] = []
    basics = data.get("basics") if isinstance(data.get("basics"), dict) else {}
    if basics.get("summary"):
        sections.append(f"个人简介：{basics['summary']}")
    proj_entries = data.get("projects") if isinstance(data.get("projects"), list) else []
    work_entries = data.get("work") if isinstance(data.get("work"), list) else []
    for idx, entry in enumerate([*proj_entries, *work_entries][:MAX_MULTI_PROJECTS], start=1):
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("company") or entry.get("position") or f"Project {idx}").strip()
        lines = [f"## {name}"]
        if entry.get("position") or entry.get("role"):
            lines.append(f"角色：{entry.get('position') or entry.get('role')}")
        if entry.get("description") or entry.get("summary"):
            lines.append(str(entry.get("description") or entry.get("summary")).strip())
        if isinstance(entry.get("keywords"), list) and entry["keywords"]:
            lines.append("技术栈：" + ", ".join(str(k) for k in entry["keywords"][:12]))
        if isinstance(entry.get("highlights"), list):
            for h in entry["highlights"][:6]:
                if str(h).strip():
                    lines.append(f"- {str(h).strip()}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections)[:24000] if sections else raw_json_text[:24000]


async def enrich_multi_projects_with_llm(
    raw_text: str,
    fallback_dossiers: list[dict[str, Any]],
    *,
    workspace_id: int | None = None,
    source_platform: str = "pasted_text",
    role_hint: str | None = None,
    source_url: str | None = None,
    split_multiple: bool = True,
) -> list[dict[str, Any]]:
    """Optionally split & synthesize 1..N projects via LLM; falls back deterministically."""
    from app.domains.project.ephemeral_scanner import _distill_dossier, enrich_dossier_with_llm

    excerpt = (raw_text or "").strip()[:12000]
    if len(excerpt) < 80:
        return fallback_dossiers
    if not split_multiple and len(fallback_dossiers) == 1:
        enriched = await enrich_dossier_with_llm(
            fallback_dossiers[0], excerpt, workspace_id=workspace_id, role_hint=role_hint
        )
        return [enriched]
    try:
        from app.ai.llm.adapter import AgentAdapter, prompt_messages
        from app.ai.llm.billing import BillingScope
        from app.ai.llm.model_registry import resolve_effective_llm_config

        cfg = await resolve_effective_llm_config(workspace_id, is_owner=True)
        if not (isinstance(cfg, dict) and cfg.get("api_key") and cfg.get("model") and cfg.get("base_url")):
            return fallback_dossiers

        platform = source_platform if source_platform in PLATFORM_META else "pasted_text"
        meta = PLATFORM_META[platform]
        sys_prompt = (
            "你是资深技术面试官与简历架构拆解专家。请从用户粘贴的经历/简历中提取所有独立项目（1到6个），"
            "严禁编造原文没有的数字或技术栈，仅输出合法 JSON："
            '{"projects":[{"name":"项目名","summary":"180字以内项目背景与核心架构",'
            '"role":"候选人角色","responsibilities":"核心职责与主导决策",'
            '"outcomes":"原文量化指标或工程成果（无则留空）","stack":["核心技术栈"],'
            '"key_highlights":["2-4条技术亮点与架构取舍"],'
            '"interview_probes":["3-5道直击原理、边界、容错与个人贡献的高难追问题"]}]}'
        )
        user_prompt = (
            f"来源平台：{meta['label_zh']}\n目标岗位：{role_hint or 'AI / 后端工程师'}\n\n"
            f"原始文本：\n{excerpt}"
        )
        res = await AgentAdapter().complete(
            prompt_messages(sys_prompt, user_prompt),
            cfg={**cfg, "output_limit": 2400},
            timeout=25.0,
            billing_scope=BillingScope(workspace_id, "project:multi_source_synthesis") if workspace_id else None,
        )
        if not res.ok or not (res.content or "").strip():
            return fallback_dossiers
        raw_json = res.content.strip()
        start_idx = raw_json.find("{")
        if start_idx < 0:
            return fallback_dossiers
        parsed, _ = json.JSONDecoder().raw_decode(raw_json[start_idx:])
        raw_projects = parsed.get("projects") if isinstance(parsed, dict) else None
        if not isinstance(raw_projects, list) or not raw_projects:
            return fallback_dossiers

        out: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_projects[:MAX_MULTI_PROJECTS]):
            if not isinstance(item, dict):
                continue
            pname = str(item.get("name") or "").strip()[:120]
            if not pname:
                continue
            summary = str(item.get("summary") or "").strip()[:1200]
            role = str(item.get("role") or role_hint or "").strip()[:160]
            resp = str(item.get("responsibilities") or "").strip()[:1200]
            outcomes = str(item.get("outcomes") or "").strip()[:1200]
            stack = [str(x).strip()[:40] for x in (item.get("stack") or []) if str(x).strip()][:12]
            highlights = [str(x).strip()[:280] for x in (item.get("key_highlights") or []) if str(x).strip()][:5]
            probes = [str(x).strip()[:280] for x in (item.get("interview_probes") or []) if str(x).strip()][:6]
            synth_text = "\n".join(filter(None, [f"# {pname}", summary, resp, outcomes, *highlights]))
            d = _distill_dossier(
                name=pname,
                text=synth_text or excerpt[:1200],
                file_tree=[],
                source_kind="text_import",
                file_kind=platform,
                role_hint=role or role_hint,
                extra={
                    "provider": platform,
                    "platform_label": meta["label_zh"],
                    "category": meta["category"],
                    "repo_url": source_url or "",
                    "owner": "",
                    "repo": "",
                    "fetch_status": "live",
                    "fetch_mode": "pasted_text",
                    "fetch_warning": "",
                    "platform_guidance": "",
                    "fallback_actions": [],
                    "needs_manual_supplement": False,
                    "deep_synthesized": True,
                },
            )
            if summary:
                d["summary"] = summary
                d["profile"]["background"] = summary
            if resp:
                d["profile"]["responsibilities"] = resp
            if outcomes:
                d["profile"]["outcomes"] = outcomes
            if stack:
                d["stack"] = list(dict.fromkeys([*stack, *d["stack"]]))[:12]
                d["profile"]["stack"] = ", ".join(d["stack"])
            if highlights:
                d["key_highlights"] = highlights
            if probes:
                d["interview_probes"] = probes
            out.append(d)
        return out or fallback_dossiers
    except Exception:
        logger.debug("multi_project_llm_enrich_failed", exc_info=True)
        return fallback_dossiers


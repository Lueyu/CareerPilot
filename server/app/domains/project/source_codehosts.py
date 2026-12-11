"""Structured API bundle fetchers for GitHub, Gitee, GitLab, GitCode, and Bitbucket."""
from __future__ import annotations

import inspect
import json
from typing import Any
from urllib.parse import quote

import httpx

from app.domains.project.sources import is_safe_source_path, redact_source

_MANIFEST_CANDIDATES = ("package.json", "pyproject.toml", "requirements.txt", "go.mod", "Cargo.toml", "pom.xml")


async def _call_resolve_github_token(
    resolver: Any,
    *,
    workspace_id: int | None = None,
    account_id: int | None = None,
    is_owner: bool = False,
) -> str:
    try:
        params = inspect.signature(resolver).parameters
        if "workspace_id" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return await resolver(
                workspace_id=workspace_id,
                account_id=account_id,
                is_owner=is_owner,
            )
    except (TypeError, ValueError):
        pass
    return await resolver()


async def _fetch_github_bundle(
    parsed: dict[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    workspace_id: int | None = None,
    account_id: int | None = None,
    is_owner: bool = False,
) -> dict[str, Any]:
    from app.domains.project import source_ingest as _si

    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    token = await _call_resolve_github_token(
        _si._resolve_github_token,
        workspace_id=workspace_id,
        account_id=account_id,
        is_owner=is_owner,
    )
    gh_headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        gh_headers["Authorization"] = f"Bearer {token}"

    if parsed["category"] == "code_profile" and owner and not repo:
        user_out = await _si.safe_fetch_external_url(
            f"https://api.github.com/users/{quote(owner, safe='')}", headers=gh_headers, transport=transport
        )
        repos_out = await _si.safe_fetch_external_url(
            f"https://api.github.com/users/{quote(owner, safe='')}/repos?sort=updated&per_page=8",
            headers=gh_headers,
            transport=transport,
        )
        if not user_out.ok:
            status = "not_found" if user_out.status_code == 404 else ("auth_required" if user_out.status_code in (401, 403) else "fetch_failed")
            return _si._failed_bundle(parsed, status, f"GitHub 用户主页拉取失败（HTTP {user_out.status_code or user_out.error_kind}）")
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
            repo_summaries.append({"full_name": rname, "url": r.get("html_url"), "html_url": r.get("html_url"), "language": rlang, "description": rdesc[:200], "stars": r.get("stargazers_count", 0)})
        top_repos = repo_summaries[:3]
        return {
            "fetch_status": "live", "fetch_mode": "live", "text": "\n".join(lines),
            "file_tree": [], "stack_hints": [r["language"] for r in repo_summaries if r.get("language")],
            "name_hint": user_data.get("name") or f"{owner} GitHub", "default_branch": "",
            "extra_meta": {"github_profile_repos": repo_summaries, "top_repos": top_repos},
            "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
        }

    base = f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    meta_out = await _si.safe_fetch_external_url(base, headers=gh_headers, transport=transport)
    if not meta_out.ok:
        if meta_out.status_code == 404:
            return _si._failed_bundle(parsed, "not_found", "GitHub 返回 404（仓库不存在或为私有仓库且未配置有效 GitHub Token）")
        if meta_out.status_code in (401, 403):
            return _si._failed_bundle(parsed, "auth_required", f"GitHub 返回 HTTP {meta_out.status_code}（需要 GitHub Token 或触发匿名限流）")
        return _si._failed_bundle(parsed, "fetch_failed", f"GitHub 连接失败（{meta_out.error_kind or meta_out.status_code}）")

    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "main")
    ref_qs = f"?ref={quote(def_branch, safe='')}" if def_branch else ""
    readme_out = await _si.safe_fetch_external_url(
        f"{base}/readme{ref_qs}", headers={**gh_headers, "Accept": "application/vnd.github.raw+json"}, transport=transport
    )
    langs_out = await _si.safe_fetch_external_url(f"{base}/languages", headers=gh_headers, transport=transport)
    tree_out = await _si.safe_fetch_external_url(
        f"{base}/git/trees/{quote(def_branch, safe='')}?recursive=1", headers=gh_headers, transport=transport
    )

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
        m_out = await _si.safe_fetch_external_url(
            f"{base}/contents/{quote(manifest_target, safe='/')}{ref_qs}", headers=gh_headers, transport=transport
        )
        if m_out.ok:
            try:
                md = json.loads(m_out.body or "{}")
                if md.get("encoding") == "base64" and md.get("content"):
                    manifest_excerpt = redact_source(_si._decode_b64_text(md["content"], 3000))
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
    from app.domains.project import source_ingest as _si

    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    if not (owner and repo):
        if parsed.get("category") == "code_profile" and owner:
            repos_out = await _si.safe_fetch_external_url(
                f"https://gitee.com/api/v5/users/{quote(owner, safe='')}/repos?sort=updated&per_page=3",
                headers={"Accept": "application/json"},
                transport=transport,
            )
            if not repos_out.ok:
                return _si._failed_bundle(parsed, "fetch_failed", f"Gitee 用户主页拉取失败（HTTP {repos_out.status_code or repos_out.error_kind}）")
            repo_list = json.loads(repos_out.body or "[]")
            repo_summaries = [
                {
                    "full_name": str(r.get("full_name") or r.get("name") or ""),
                    "url": r.get("html_url"),
                    "html_url": r.get("html_url"),
                    "language": str(r.get("language") or ""),
                    "description": str(r.get("description") or "")[:200],
                    "stars": r.get("stargazers_count", 0),
                }
                for r in repo_list[:3] if isinstance(r, dict)
            ]
            return {
                "fetch_status": "live", "fetch_mode": "live",
                "text": "\n".join(f"- {r['full_name']}: {r['description']}" for r in repo_summaries) or f"# {owner} Gitee",
                "file_tree": [], "stack_hints": [r["language"] for r in repo_summaries if r.get("language")],
                "name_hint": f"{owner} Gitee", "default_branch": "",
                "extra_meta": {"top_repos": repo_summaries},
                "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
            }
        return _si._failed_bundle(parsed, "fetch_failed", "Gitee 链接缺少完整的 owner/repo 信息。")
    base = f"https://gitee.com/api/v5/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    meta_out = await _si.safe_fetch_external_url(base, headers={"Accept": "application/json"}, transport=transport)
    if not meta_out.ok:
        status = "not_found" if meta_out.status_code == 404 else ("auth_required" if meta_out.status_code in (401, 403) else "fetch_failed")
        return _si._failed_bundle(parsed, status, f"Gitee API 返回 HTTP {meta_out.status_code or meta_out.error_kind}")
    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "master")
    rm_out = await _si.safe_fetch_external_url(
        f"{base}/readme?ref={quote(def_branch, safe='')}", headers={"Accept": "application/json"}, transport=transport
    )
    readme = ""
    if rm_out.ok:
        try:
            rm_data = json.loads(rm_out.body or "{}")
            readme = _si._decode_b64_text(rm_data.get("content") or "", 10000)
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
    from app.domains.project import source_ingest as _si

    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    if not (owner and repo):
        if parsed.get("category") == "code_profile" and owner:
            repos_out = await _si.safe_fetch_external_url(
                f"https://gitee.com/api/v5/users/{quote(owner, safe='')}/repos?sort=updated&per_page=3",
                headers={"Accept": "application/json"},
                transport=transport,
            )
            if not repos_out.ok:
                return _si._failed_bundle(parsed, "fetch_failed", f"Gitee 用户主页拉取失败（HTTP {repos_out.status_code or repos_out.error_kind}）")
            repo_list = json.loads(repos_out.body or "[]")
            repo_summaries = [
                {
                    "full_name": str(r.get("full_name") or r.get("name") or ""),
                    "url": r.get("html_url"),
                    "html_url": r.get("html_url"),
                    "language": str(r.get("language") or ""),
                    "description": str(r.get("description") or "")[:200],
                    "stars": r.get("stargazers_count", 0),
                }
                for r in repo_list[:3] if isinstance(r, dict)
            ]
            return {
                "fetch_status": "live", "fetch_mode": "live",
                "text": "\n".join(f"- {r['full_name']}: {r['description']}" for r in repo_summaries) or f"# {owner} Gitee",
                "file_tree": [], "stack_hints": [r["language"] for r in repo_summaries if r.get("language")],
                "name_hint": f"{owner} Gitee", "default_branch": "",
                "extra_meta": {"top_repos": repo_summaries},
                "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
            }
        return _si._failed_bundle(parsed, "fetch_failed", "Gitee 链接缺少完整的 owner/repo 信息。")
    proj_path = quote(f"{owner}/{repo}", safe="")
    base = f"https://gitlab.com/api/v4/projects/{proj_path}"
    meta_out = await _si.safe_fetch_external_url(base, headers={"Accept": "application/json"}, transport=transport)
    if not meta_out.ok:
        status = "not_found" if meta_out.status_code == 404 else ("auth_required" if meta_out.status_code in (401, 403) else "fetch_failed")
        return _si._failed_bundle(parsed, status, f"GitLab API 返回 HTTP {meta_out.status_code or meta_out.error_kind}")
    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "main")
    langs_out = await _si.safe_fetch_external_url(f"{base}/languages", headers={"Accept": "application/json"}, transport=transport)
    rm_out = await _si.safe_fetch_external_url(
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
    from app.domains.project import source_ingest as _si

    owner, repo, branch = parsed["owner"], parsed["repo"], parsed["branch"]
    if not (owner and repo):
        if parsed.get("category") == "code_profile" and owner:
            repos_out = await _si.safe_fetch_external_url(
                f"https://gitee.com/api/v5/users/{quote(owner, safe='')}/repos?sort=updated&per_page=3",
                headers={"Accept": "application/json"},
                transport=transport,
            )
            if not repos_out.ok:
                return _si._failed_bundle(parsed, "fetch_failed", f"Gitee 用户主页拉取失败（HTTP {repos_out.status_code or repos_out.error_kind}）")
            repo_list = json.loads(repos_out.body or "[]")
            repo_summaries = [
                {
                    "full_name": str(r.get("full_name") or r.get("name") or ""),
                    "url": r.get("html_url"),
                    "html_url": r.get("html_url"),
                    "language": str(r.get("language") or ""),
                    "description": str(r.get("description") or "")[:200],
                    "stars": r.get("stargazers_count", 0),
                }
                for r in repo_list[:3] if isinstance(r, dict)
            ]
            return {
                "fetch_status": "live", "fetch_mode": "live",
                "text": "\n".join(f"- {r['full_name']}: {r['description']}" for r in repo_summaries) or f"# {owner} Gitee",
                "file_tree": [], "stack_hints": [r["language"] for r in repo_summaries if r.get("language")],
                "name_hint": f"{owner} Gitee", "default_branch": "",
                "extra_meta": {"top_repos": repo_summaries},
                "fetch_warning": "", "platform_guidance": "", "fallback_actions": [], "needs_manual_supplement": False,
            }
        return _si._failed_bundle(parsed, "fetch_failed", "Gitee 链接缺少完整的 owner/repo 信息。")
    token = await _si._resolve_gitcode_token()
    gc_headers = {"Accept": "application/json"}
    if token:
        gc_headers["PRIVATE-TOKEN"] = token
    base = f"https://gitcode.com/api/v5/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    meta_out = await _si.safe_fetch_external_url(base, headers=gc_headers, transport=transport)
    if not meta_out.ok:
        status = "not_found" if meta_out.status_code == 404 else ("auth_required" if meta_out.status_code in (401, 403) else "fetch_failed")
        return _si._failed_bundle(parsed, status, f"GitCode API 返回 HTTP {meta_out.status_code or meta_out.error_kind}")
    meta = json.loads(meta_out.body or "{}")
    def_branch = branch or str(meta.get("default_branch") or "master")
    rm_out = await _si.safe_fetch_external_url(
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
    from app.domains.project import source_ingest as _si

    owner, repo = parsed["owner"], parsed["repo"]
    if not (owner and repo):
        return await _si._fetch_webpage_bundle(parsed, transport=transport)
    out = await _si.safe_fetch_external_url(
        f"https://api.bitbucket.org/2.0/repositories/{quote(owner, safe='')}/{quote(repo, safe='')}",
        headers={"Accept": "application/json"},
        transport=transport,
    )
    if not out.ok:
        status = "not_found" if out.status_code == 404 else ("auth_required" if out.status_code in (401, 403) else "fetch_failed")
        return _si._failed_bundle(parsed, status, f"Bitbucket API 返回 HTTP {out.status_code or out.error_kind}")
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

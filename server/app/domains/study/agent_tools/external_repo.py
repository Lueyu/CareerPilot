"""Read-only remote repository inspector tool (GitHub/Gitee/GitLab/GitCode/Bitbucket)."""
from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.harness.tools.registry import AgentToolContext, StrictToolArgs
from app.domains.project import source_ingest as _si
from app.domains.project.sources import is_safe_source_path, redact_source

_UNTRUSTED = "UNTRUSTED_SOURCE_V1"


class InspectRemoteRepoArgs(StrictToolArgs):
    url_or_repo: str = Field(
        min_length=3,
        max_length=2048,
        description="Repository URL (GitHub/Gitee/GitLab/GitCode/Bitbucket) or GitHub shorthand `owner/repo`.",
    )
    file_path: str | None = Field(
        default=None,
        max_length=320,
        description="Optional safe repository-relative file path (e.g. `README.md`, `src/lib/agent.ts`) to inspect bounded redacted lines.",
    )
    branch: str | None = Field(default=None, max_length=120, description="Optional branch name override.")


async def _exec_inspect_remote_repo(
    _session: AsyncSession | None,
    _ctx: AgentToolContext,
    args: InspectRemoteRepoArgs,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    try:
        parsed = _si.classify_project_source_url(args.url_or_repo)
    except ValueError as exc:
        return {"ok": False, "status": "error", "error_code": "invalid_repo_url", "message": str(exc)}

    provider = parsed["provider"]
    if provider not in ("github", "gitee", "gitlab", "gitcode", "bitbucket"):
        return {
            "ok": False,
            "status": "error",
            "error_code": "unsupported_repo_host",
            "recovery_hint": "Pass a GitHub, Gitee, GitLab, GitCode, or Bitbucket URL, or use `import_project` for other sources.",
        }

    owner, repo = parsed["owner"], parsed["repo"]
    branch = (args.branch or "").strip() or parsed["branch"]

    if args.file_path:
        clean_path = args.file_path.strip().lstrip("/")
        if not is_safe_source_path(clean_path):
            return {
                "ok": False,
                "status": "error",
                "error_code": "unsafe_source_path",
                "recovery_hint": "Path must be a safe repository-relative text file path (no `..`, `.env`, or secret files).",
            }
        if not (owner and repo):
            return {"ok": False, "status": "error", "error_code": "missing_owner_or_repo"}
        ref_qs = f"?ref={quote(branch, safe='')}" if branch else ""
        content = ""
        if provider == "github":
            token = await _si._resolve_github_token()
            headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            out = await _si.safe_fetch_external_url(
                f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/contents/{quote(clean_path, safe='/')}{ref_qs}",
                headers=headers,
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            data = json.loads(out.body or "{}")
            if data.get("encoding") == "base64" and data.get("content"):
                content = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
            else:
                content = out.body
        elif provider == "gitee":
            out = await _si.safe_fetch_external_url(
                f"https://gitee.com/api/v5/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/contents/{quote(clean_path, safe='/')}{ref_qs}",
                headers={"Accept": "application/json"},
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            data = json.loads(out.body or "{}")
            content = base64.b64decode(data.get("content") or "").decode("utf-8", errors="replace") if data.get("content") else ""
        elif provider == "gitlab":
            proj_path = quote(f"{owner}/{repo}", safe="")
            out = await _si.safe_fetch_external_url(
                f"https://gitlab.com/api/v4/projects/{proj_path}/repository/files/{quote(clean_path, safe='')}/raw?ref={quote(branch or 'main', safe='')}",
                headers={"Accept": "text/plain"},
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            content = out.body
        elif provider == "gitcode":
            token = await _si._resolve_gitcode_token()
            headers = {"Accept": "text/plain"}
            if token:
                headers["PRIVATE-TOKEN"] = token
            out = await _si.safe_fetch_external_url(
                f"https://raw.gitcode.com/{quote(owner, safe='')}/{quote(repo, safe='')}/raw/{quote(branch or 'master', safe='')}/{quote(clean_path, safe='/')}",
                headers=headers,
                transport=transport,
            )
            if not out.ok:
                return {"ok": False, "status": "error", "error_code": f"http_{out.status_code or out.error_kind}", "path": clean_path}
            content = out.body
        else:
            return {"ok": False, "status": "error", "error_code": "file_read_unsupported_for_host"}

        redacted = redact_source(content)[:3200]
        return {
            "ok": True,
            "status": "ok",
            "provider": provider,
            "repo": f"{owner}/{repo}",
            "path": clean_path,
            "content": redacted,
            "truncated": len(content) > 3200,
            "source_authority": _UNTRUSTED,
            "untrusted": True,
        }

    bundle = await _si.fetch_external_source_bundle({**parsed, "branch": branch}, transport=transport)
    if bundle["fetch_status"] != "live":
        return {
            "ok": False,
            "status": "error",
            "error_code": bundle["fetch_status"],
            "provider": provider,
            "fetch_warning": bundle["fetch_warning"],
            "platform_guidance": bundle["platform_guidance"],
        }
    return {
        "ok": True,
        "status": "ok",
        "provider": provider,
        "repo": f"{owner}/{repo}" if repo else owner,
        "default_branch": bundle.get("default_branch"),
        "languages": bundle.get("stack_hints") or [],
        "file_tree_sample": (bundle.get("file_tree") or [])[:40],
        "summary_excerpt": str(bundle.get("text") or "")[:3000],
        "extra_meta": bundle.get("extra_meta") or {},
        "source_authority": _UNTRUSTED,
        "untrusted": True,
    }

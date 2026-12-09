"""Privacy-first RAM-only ephemeral file/ZIP & safe external URL project scanner.

All uploaded bytes stay in memory (`bytearray` / `io.BytesIO`) and are explicitly zeroed
and closed in `finally`. Zero raw user files are ever written to disk or DB.
"""
from __future__ import annotations

import html
import io
import ipaddress
import json
import logging
import re
import zipfile
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx

from app.platform.security.outbound import ModelOutboundPolicy, OutboundPolicyError, parse_endpoint, vetted_target

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_ZIP_ENTRIES = 200
MAX_ZIP_READ_BYTES = 1_500_000
MAX_EXTRACTED_CHARS = 24_000

_IGNORED_DIRS = frozenset({
    ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", ".mypy_cache", ".pytest_cache",
})
_BINARY_SUFFIXES = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".svg", ".mp4", ".mp3", ".wav", ".pdf",
    ".woff", ".woff2", ".ttf", ".eot", ".pyc", ".pyo", ".so", ".dll", ".dylib", ".exe", ".bin", ".zip", ".tar", ".gz",
})
_PRIORITY_NAMES = frozenset({
    "readme.md", "readme.txt", "readme", "package.json", "pyproject.toml",
    "requirements.txt", "go.mod", "cargo.toml", "pom.xml", "dockerfile", "docker-compose.yml",
})
_STACK_VOCAB: tuple[tuple[str, str], ...] = (
    ("python", "Python"), ("fastapi", "FastAPI"), ("django", "Django"), ("flask", "Flask"),
    ("pytorch", "PyTorch"), ("tensorflow", "TensorFlow"), ("langgraph", "LangGraph"),
    ("langchain", "LangChain"), ("llamaindex", "LlamaIndex"), ("vllm", "vLLM"),
    ("rag", "RAG"), ("pgvector", "pgvector"), ("milvus", "Milvus"), ("qdrant", "Qdrant"),
    ("mcp", "MCP"), ("agent", "AI Agent"), ("postgresql", "PostgreSQL"), ("postgres", "PostgreSQL"),
    ("mysql", "MySQL"), ("redis", "Redis"), ("kafka", "Kafka"), ("elasticsearch", "Elasticsearch"),
    ("clickhouse", "ClickHouse"), ("docker", "Docker"), ("kubernetes", "Kubernetes"), ("k8s", "Kubernetes"),
    ("react", "React"), ("typescript", "TypeScript"), ("next.js", "Next.js"), ("nextjs", "Next.js"),
    ("vue", "Vue"), ("node.js", "Node.js"), ("nodejs", "Node.js"), ("vite", "Vite"),
    ("golang", "Go"), ("spring boot", "Spring Boot"), ("java", "Java"), ("rust", "Rust"),
    ("grpc", "gRPC"), ("graphql", "GraphQL"), ("sqlalchemy", "SQLAlchemy"), ("celery", "Celery"),
    ("prometheus", "Prometheus"), ("opentelemetry", "OpenTelemetry"), ("openai", "OpenAI API"), ("gemini", "Gemini API"),
)


_PG_UNSAFE_CHARS_RE = re.compile(r"[\x00\ud800-\udfff]")


def _sanitize_pg_text(value: str) -> str:
    """Strip NUL bytes and lone UTF-16 surrogates rejected by PostgreSQL TEXT/JSONB."""
    return _PG_UNSAFE_CHARS_RE.sub("", value) if value else ""


def _decode_text_bytes(raw: bytes | bytearray) -> str:
    data = bytes(raw)
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return _sanitize_pg_text(data.decode(enc))
        except UnicodeDecodeError:
            continue
    return _sanitize_pg_text(data.decode("utf-8", errors="replace"))


def _zero_and_close(buf: bytearray | None, streams: list[io.BytesIO]) -> None:
    for st in streams:
        try:
            st.close()
        except Exception:
            pass
    streams.clear()
    if buf is not None:
        if len(buf):
            buf[:] = b"\x00" * len(buf)
        buf.clear()


def _extract_pdf_in_memory(buf: bytearray, streams: list[io.BytesIO]) -> str:
    parts: list[str] = []
    try:
        import pypdf  # type: ignore[import-not-found]

        stream = io.BytesIO(buf)
        streams.append(stream)
        for page in pypdf.PdfReader(stream).pages[:40]:
            if txt := (page.extract_text() or "").strip():
                parts.append(txt)
    except Exception:
        parts = []
    if not parts:
        try:
            import fitz  # type: ignore[import-not-found]

            doc = fitz.open(stream=bytes(buf), filetype="pdf")
            try:
                parts = [t for p in list(doc)[:40] if (t := (p.get_text("text") or "").strip())]
            finally:
                doc.close()
        except Exception:
            parts = []
    if parts:
        return "\n\n".join(parts)[:MAX_EXTRACTED_CHARS]
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]+", " ", _decode_text_bytes(buf)).strip()[:MAX_EXTRACTED_CHARS]


def _extract_docx_in_memory(buf: bytearray, streams: list[io.BytesIO]) -> str:
    parts: list[str] = []
    try:
        import docx  # type: ignore[import-not-found]

        stream = io.BytesIO(buf)
        streams.append(stream)
        document = docx.Document(stream)
        parts.extend(p.text.strip() for p in document.paragraphs if p.text.strip())
        for table in document.tables:
            for row in table.rows:
                if cells := [c.text.strip() for c in row.cells if c.text.strip()]:
                    parts.append(" | ".join(cells))
    except Exception:
        parts = []
    if not parts:
        try:
            stream = io.BytesIO(buf)
            streams.append(stream)
            with zipfile.ZipFile(stream, "r") as zf:
                root = ElementTree.fromstring(zf.read("word/document.xml"))
            nodes = [n.text.strip() for n in root.iter() if n.text and n.text.strip()]
            parts = [" ".join(nodes)] if nodes else []
        except Exception:
            parts = []
    return ("\n".join(parts) if parts else _decode_text_bytes(buf))[:MAX_EXTRACTED_CHARS]


def _extract_zip_in_memory(buf: bytearray, streams: list[io.BytesIO]) -> tuple[str, list[str]]:
    stream = io.BytesIO(buf)
    streams.append(stream)
    tree_sample: list[str] = []
    priority_chunks: list[str] = []
    other_chunks: list[str] = []
    bytes_read = 0
    with zipfile.ZipFile(stream, "r") as zf:
        for info in [i for i in zf.infolist() if not i.is_dir()][:MAX_ZIP_ENTRIES]:
            norm = info.filename.replace("\\", "/").lstrip("/")
            path = PurePosixPath(norm)
            if not norm or ".." in path.parts or any(part in _IGNORED_DIRS for part in path.parts):
                continue
            if len(tree_sample) < 60:
                tree_sample.append(norm)
            suffix = path.suffix.lower()
            if suffix in _BINARY_SUFFIXES or info.file_size <= 0 or info.file_size > 250_000 or bytes_read >= MAX_ZIP_READ_BYTES:
                continue
            raw_entry = bytearray(zf.read(info))
            try:
                bytes_read += len(raw_entry)
                excerpt = _decode_text_bytes(raw_entry).strip()[:4000]
            finally:
                raw_entry[:] = b"\x00" * len(raw_entry)
                raw_entry.clear()
            if excerpt:
                block = f"--- FILE: {norm} ---\n{excerpt}"
                (priority_chunks if (path.name.lower() in _PRIORITY_NAMES or suffix in (".md", ".txt", ".toml", ".json")) else other_chunks).append(block)
    return "\n\n".join([*priority_chunks, *other_chunks])[:MAX_EXTRACTED_CHARS], tree_sample


def extract_text_from_upload_bytes(filename: str, raw_bytes: bytes) -> tuple[str, list[str], str]:
    """Strictly in-memory parser for PDF/DOCX/MD/TXT/ZIP. Zeroes bytearray & closes BytesIO in finally."""
    if not raw_bytes:
        raise ValueError("Uploaded file is empty")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Uploaded file exceeds maximum size ({MAX_UPLOAD_BYTES // (1024 * 1024)}MB)")
    safe_name = PurePosixPath(filename.replace("\\", "/")).name or "upload.txt"
    suffix = PurePosixPath(safe_name).suffix.lower()
    buf = bytearray(raw_bytes)
    streams: list[io.BytesIO] = []
    try:
        if suffix == ".zip":
            try:
                text, tree = _extract_zip_in_memory(buf, streams)
                return _sanitize_pg_text(text), [_sanitize_pg_text(p) for p in tree], "zip"
            except zipfile.BadZipFile as exc:
                raise ValueError("Invalid ZIP archive") from exc
        if suffix == ".pdf":
            return _sanitize_pg_text(_extract_pdf_in_memory(buf, streams)), [], "pdf"
        if suffix == ".docx":
            return _sanitize_pg_text(_extract_docx_in_memory(buf, streams)), [], "docx"
        kind = "markdown" if suffix in (".md", ".markdown") else "text"
        return _sanitize_pg_text(_decode_text_bytes(buf))[:MAX_EXTRACTED_CHARS], [], kind
    finally:
        _zero_and_close(buf, streams)


def _detect_stack(text: str, file_tree: list[str]) -> list[str]:
    low = f"{text}\n{' '.join(file_tree)}".lower()
    found: list[str] = []
    for token, label in _STACK_VOCAB:
        if label in found:
            continue
        pat = rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])" if token.isascii() else re.escape(token)
        if re.search(pat, low):
            found.append(label)
    ext_map = {".py": "Python", ".ts": "TypeScript", ".tsx": "React", ".go": "Go", ".rs": "Rust", ".java": "Java"}
    for path in file_tree:
        if (lbl := ext_map.get(PurePosixPath(path).suffix.lower())) and lbl not in found:
            found.append(lbl)
    return found[:12]


def _infer_project_name(filename: str, text: str, file_tree: list[str], fallback_name: str = "") -> str:
    if fallback_name.strip():
        return fallback_name.strip()[:120]
    for line in text.splitlines()[:40]:
        if (m := re.match(r"^\s*#\s+(.+?)\s*$", line)) and 2 <= len(m.group(1).strip()) <= 80:
            return re.sub(r"[`*#]", "", m.group(1)).strip()[:120]
    if m_pkg := re.search(r'"name"\s*:\s*"([A-Za-z0-9._/@ -]{2,60})"', text):
        return m_pkg.group(1).strip().split("/")[-1][:120]
    if m_toml := re.search(r'(?m)^\s*name\s*=\s*"([A-Za-z0-9._ -]{2,60})"', text):
        return m_toml.group(1).strip()[:120]
    roots = {PurePosixPath(p).parts[0] for p in file_tree if len(PurePosixPath(p).parts) > 1}
    if len(roots) == 1:
        return next(iter(roots))[:120]
    stem = PurePosixPath(filename.replace("\\", "/")).stem
    return (re.sub(r"[_-]+", " ", stem).strip() or "本地解析项目")[:120]


def _extract_sentences(text: str) -> list[str]:
    out: list[str] = []
    for raw_ln in text.splitlines():
        ln = re.sub(r"^\s*[-*•\d.)]+\s*", "", raw_ln).strip()
        if not ln or ln.startswith(("--- FILE:", "```", "{", "}", "[", "]")):
            continue
        for seg in re.split(r"(?<=[。！？!?])\s+|\n+", ln):
            s = re.sub(r"\s+", " ", seg).strip(" #*`")
            if 10 <= len(s) <= 260:
                out.append(s)
    return out


def _distill_dossier(
    *, name: str, text: str, file_tree: list[str], source_kind: str,
    source_filename: str | None = None, file_kind: str = "text",
    role_hint: str | None = None, extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    stack = _detect_stack(text, file_tree)
    sents = _extract_sentences(text)
    metric_re = re.compile(r"(\d+(?:\.\d+)?\s*(?:%|ms|s|秒|倍|x|QPS|TPS|万|k|K|MB|GB)|提升|降低|减少|加速|召回率|准确率|延迟)")
    decision_re = re.compile(r"(选型|架构|权衡|方案|降级|重试|幂等|缓存|分块|重排|异步|隔离|trade-?off|architecture|pipeline|hybrid)", re.I)
    challenge_re = re.compile(r"(瓶颈|故障|挑战|难点|抖动|超时|漂移|冲突|OOM|死锁|幻觉|latency|timeout|bottleneck)", re.I)

    outcomes_list = [s for s in sents if metric_re.search(s)][:4]
    decisions_list = [s for s in sents if decision_re.search(s)][:4]
    challenges_list = [s for s in sents if challenge_re.search(s)][:3]
    highlights = list(dict.fromkeys([*outcomes_list, *decisions_list, *sents[:5]]))[:5]
    if not highlights:
        highlights = [f"围绕 {name} 完成核心模块设计与工程落地" + (f"（技术栈：{', '.join(stack[:4])}）" if stack else "")]
    summary = " ".join(sents[:2])[:360] if sents else f"{name} 项目技术画像（{', '.join(stack[:5]) or '通用工程'}）。"
    stack_str = ", ".join(stack)

    probes = []
    if stack:
        probes.append(f"在「{name}」中，为什么选择 {' + '.join(stack[:2])} 组合？有哪些关键权衡与替代方案？")
    if outcomes_list:
        probes.append(f"针对你在「{name}」提到的指标变化（{outcomes_list[0][:48]}），基线如何测定，收益如何归因？")
    probes.append(f"如果「{name}」遇到流量激增或上游超时，你的降级、限流与数据一致性边界是什么？")
    probes.append(f"在「{name}」中哪部分是你独立主导落地的，最棘手的一次故障是如何定位修复的？")

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "project"
    memories: list[dict[str, Any]] = [{
        "mtype": "ProjectUnderstanding", "slot_key": f"project:{slug}:overview", "importance": 0.88,
        "content": f"项目「{name}」概述：{summary}" + (f" 核心技术栈：{stack_str}。" if stack_str else ""),
    }]
    if highlights:
        memories.append({"mtype": "ProjectUnderstanding", "slot_key": f"project:{slug}:highlights", "importance": 0.84, "content": f"项目「{name}」核心亮点与指标：" + "；".join(highlights[:3])})
    if decisions_list:
        memories.append({"mtype": "ProjectUnderstanding", "slot_key": f"project:{slug}:decisions", "importance": 0.82, "content": f"项目「{name}」关键架构取舍：" + "；".join(decisions_list[:2])})

    profile = {
        "background": summary, "role": (role_hint or "").strip() or "核心开发与架构负责人",
        "responsibilities": "；".join(highlights[:3])[:1200], "stack": stack_str,
        "decisions": "；".join(decisions_list[:3])[:1200], "challenges": "；".join(challenges_list[:3])[:1200],
        "outcomes": "；".join(outcomes_list[:3])[:1200], "boundaries": "由隐私优先内存扫描生成，待在聊天中补充个人贡献边界。",
    }
    return {
        "name": name, "source_kind": source_kind, "source_filename": source_filename, "file_kind": file_kind,
        "stack": stack, "summary": summary, "profile": profile, "key_highlights": highlights,
        "interview_probes": probes[:5], "file_tree_sample": file_tree[:40], "memories": memories,
        "raw_file_persisted": False, **(extra or {}),
    }


def scan_ephemeral_upload_bytes(
    filename: str, raw_bytes: bytes, *, role_hint: str | None = None,
    llm_adapter: Any = None, workspace_id: int | None = None,
) -> dict[str, Any]:
    """Parse PDF/DOCX/MD/TXT/ZIP strictly in RAM, distill structured dossier + memories, zero raw bytes."""
    _ = llm_adapter, workspace_id
    text, file_tree, file_kind = extract_text_from_upload_bytes(filename, raw_bytes)
    safe_name = PurePosixPath(filename.replace("\\", "/")).name or "upload.txt"
    return _distill_dossier(
        name=_infer_project_name(safe_name, text, file_tree), text=text, file_tree=file_tree,
        source_kind="ephemeral_upload", source_filename=safe_name, file_kind=file_kind, role_hint=role_hint,
    )


def validate_external_project_url(url: str) -> dict[str, Any]:
    """Validate external http/https project URL against SSRF/private IP rules and classify provider."""
    raw = (url or "").strip()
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

    segs = [s for s in parts.path.strip("/").split("/") if s]
    provider, owner, repo = "portfolio", "", ""
    if host in ("github.com", "www.github.com"):
        provider, owner, repo = "github", segs[0] if segs else "", segs[1].removesuffix(".git") if len(segs) >= 2 else ""
    elif host in ("gitlab.com", "www.gitlab.com"):
        provider, owner, repo = "gitlab", segs[0] if segs else "", segs[-1].removesuffix(".git") if len(segs) >= 2 else ""
    elif host in ("gitcode.com", "www.gitcode.com"):
        provider, owner, repo = "gitcode", segs[0] if segs else "", segs[1].removesuffix(".git") if len(segs) >= 2 else ""
    elif "linkedin.com" in host:
        provider, owner = "linkedin", (segs[1] if len(segs) >= 2 and segs[0] == "in" else (segs[0] if segs else ""))
    return {"url": raw, "origin_url": origin_url, "endpoint": endpoint, "host": host, "provider": provider, "owner": owner, "repo": repo}


def _strip_html_to_text(raw_html: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html)
    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", cleaned)
    meta_m = re.search(r'(?is)<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', cleaned)
    body = re.sub(r"(?is)<[^>]+>", "\n", cleaned)
    parts = [*(["# " + html.unescape(title_m.group(1)).strip()] if title_m else []),
             *([html.unescape(meta_m.group(1)).strip()] if meta_m else []), html.unescape(body)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(parts)).strip()[:MAX_EXTRACTED_CHARS]


async def scan_external_project_url(
    url: str, *, role_hint: str | None = None, llm_adapter: Any = None,
    workspace_id: int | None = None, fetch_remote: bool = True,
) -> dict[str, Any]:
    """Validate and scan GitHub/GitLab/LinkedIn/portfolio URL with resilient offline fallback."""
    _ = llm_adapter, workspace_id
    parsed = validate_external_project_url(url)
    provider, owner, repo = parsed["provider"], parsed["owner"], parsed["repo"]
    fetched_text, fetch_mode, extra_meta = "", "fallback_offline", {}

    if fetch_remote:
        try:
            await vetted_target(parsed["endpoint"], ModelOutboundPolicy(frozenset()), timeout=2.5)
            headers = {"User-Agent": "InterviewBuddy-Scanner/5.0", "Accept": "application/json, text/html;q=0.9"}
            async with httpx.AsyncClient(timeout=4.0, follow_redirects=False) as client:
                if provider == "github" and owner and repo:
                    resp = await client.get(f"https://api.github.com/repos/{owner}/{repo}", headers={**headers, "Accept": "application/vnd.github+json"})
                    if resp.status_code == 200:
                        data = resp.json()
                        fetched_text = "\n".join(filter(None, [
                            f"# {data.get('name') or repo}", data.get("description") or "",
                            f"Primary language: {data['language']}" if data.get("language") else "",
                            f"Topics: {', '.join(data.get('topics') or [])}" if data.get("topics") else "",
                        ]))
                        extra_meta.update(stars=data.get("stargazers_count"), default_branch=data.get("default_branch") or "main")
                        fetch_mode = "live"
                else:
                    resp = await client.get(parsed["url"], headers=headers)
                    if 200 <= resp.status_code < 300:
                        raw_body = resp.text[:40_000]
                        fetched_text = _strip_html_to_text(raw_body) if "html" in (resp.headers.get("content-type") or "").lower() else raw_body[:MAX_EXTRACTED_CHARS]
                        fetch_mode = "live"
        except Exception:
            fetch_mode = "fallback_offline"

    if not fetched_text:
        if provider in ("github", "gitlab", "gitcode") and owner and repo:
            fetched_text = f"# {repo}\n来自 {provider.upper()} 的项目仓库 {owner}/{repo}（{parsed['url']}），围绕 {role_hint or 'AI 工程与后端系统'} 进行架构设计、核心代码实现与工程化部署。"
        elif provider == "linkedin":
            fetched_text = f"# {owner or 'LinkedIn'} 职业经历档案\n在线职业档案：{parsed['url']}，聚焦 {role_hint or '核心岗位经验与量化项目成果'}。"
        else:
            slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff_-]+", " ", parsed["host"]).strip()
            fetched_text = f"# {repo or owner or slug}\n在线作品集与项目主页：{parsed['url']}，展示 {role_hint or '端到端项目交付与技术沉淀'}。"

    default_name = repo or (f"{owner} ({provider})" if owner else parsed["host"])
    return _distill_dossier(
        name=_infer_project_name(default_name, fetched_text, [], fallback_name=repo or ""),
        text=fetched_text, file_tree=[], source_kind="url_scan", file_kind=provider, role_hint=role_hint,
        extra={"provider": provider, "owner": owner, "repo": repo, "repo_url": parsed["url"], "fetch_mode": fetch_mode, **extra_meta},
    )


async def enrich_dossier_with_llm(
    dossier: dict[str, Any],
    raw_excerpt: str,
    *,
    workspace_id: int | None = None,
    role_hint: str | None = None,
) -> dict[str, Any]:
    """Optional deep LLM synthesis for ephemeral ZIP/resume uploads or non-repo URLs.

    Gracefully returns the deterministic dossier unchanged if no LLM is configured or on any failure.
    """
    fallback = {**dossier, "deep_synthesized": False}
    excerpt = (raw_excerpt or "").strip()[:10000]
    if len(excerpt) < 80:
        return fallback
    try:
        from app.ai.llm.adapter import AgentAdapter, prompt_messages
        from app.ai.llm.billing import BillingScope
        from app.ai.llm.model_registry import resolve_effective_llm_config

        cfg = await resolve_effective_llm_config(workspace_id, is_owner=True)
        if not (isinstance(cfg, dict) and cfg.get("api_key") and cfg.get("model") and cfg.get("base_url")):
            return fallback
        sys_prompt = (
            "你是资深技术面试官与架构师。请基于用户提供的项目/简历摘录做深度架构拆解，仅输出合法 JSON："
            '{"summary":"200字以内核心架构与业务价值总结",'
            '"responsibilities":"候选人核心职责与主导决策",'
            '"outcomes":"可量化成果或关键工程指标（未知则注明待补充）",'
            '"key_highlights":["3-5条深度架构亮点或技术取舍"],'
            '"interview_probes":["5道直击原理、边界条件、故障降级与个人贡献的高难面试追问题"],'
            '"stack":["识别出的核心技术栈标签"]}'
        )
        user_prompt = (
            f"项目名：{dossier.get('name')}\n目标岗位：{role_hint or 'AI / 后端工程师'}\n"
            f"目录样本：{', '.join((dossier.get('file_tree_sample') or [])[:30])}\n\n"
            f"原始摘录：\n{excerpt}"
        )
        adapter = AgentAdapter()
        scope = BillingScope(workspace_id, "project:ephemeral_deep_synthesis") if workspace_id else None
        res = await adapter.complete(
            prompt_messages(sys_prompt, user_prompt),
            cfg={**cfg, "output_limit": 1600},
            timeout=25.0,
            billing_scope=scope,
        )
        if not res.ok or not (res.content or "").strip():
            return fallback
        raw_json = res.content.strip()
        start_idx = raw_json.find("{")
        if start_idx < 0:
            return fallback
        parsed, _ = json.JSONDecoder().raw_decode(raw_json[start_idx:])
        if not isinstance(parsed, dict):
            return fallback
        updated = dict(dossier)
        profile = dict(updated.get("profile") or {})
        if isinstance(parsed.get("summary"), str) and parsed["summary"].strip():
            updated["summary"] = parsed["summary"].strip()[:1200]
            profile["background"] = updated["summary"]
        if isinstance(parsed.get("responsibilities"), str) and parsed["responsibilities"].strip():
            profile["responsibilities"] = parsed["responsibilities"].strip()[:1200]
        if isinstance(parsed.get("outcomes"), str) and parsed["outcomes"].strip():
            profile["outcomes"] = parsed["outcomes"].strip()[:1200]
        if isinstance(parsed.get("key_highlights"), list):
            hl = [str(x).strip()[:280] for x in parsed["key_highlights"] if str(x).strip()][:5]
            if hl:
                updated["key_highlights"] = hl
        if isinstance(parsed.get("interview_probes"), list):
            probes = [str(x).strip()[:280] for x in parsed["interview_probes"] if str(x).strip()][:6]
            if probes:
                updated["interview_probes"] = probes
        if isinstance(parsed.get("stack"), list):
            st = list(dict.fromkeys([*(updated.get("stack") or []), *(str(x).strip()[:40] for x in parsed["stack"] if str(x).strip())]))[:12]
            if st:
                updated["stack"] = st
                profile["stack"] = ", ".join(st)
        updated["profile"] = profile
        updated["deep_synthesized"] = True
        return updated
    except Exception:
        logger.debug("ephemeral_dossier_llm_enrich_failed", exc_info=True)
        return fallback

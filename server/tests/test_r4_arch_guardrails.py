"""R4 架构禁止项静态守护测试（严格基于 SPEC.md §4 边界契约）。

仅扫描依赖清单、AST 导入、前端 import/require 与部署/CI 编排配置，
避免对题库/面经文本或教学正则（如 grill_engine）产生误报。
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = REPO_ROOT / "server"
WEB_DIR = REPO_ROOT / "web"

FORBIDDEN_PYTHON_MODULES = frozenset({
    "kafka",
    "confluent_kafka",
    "aiokafka",
    "temporalio",
    "temporal",
    "ray",
    "kueue",
    "volcano",
    "vllm",
    "sglang",
    "tritonclient",
    "prefix_aware_router",
    "firecracker",
    "autogen",
    "pyautogen",
    "crewai",
    "langgraph",
})

FORBIDDEN_PACKAGE_NAMES = frozenset({
    "kafka",
    "kafka-python",
    "kafkajs",
    "confluent-kafka",
    "aiokafka",
    "temporalio",
    "temporal",
    "@temporalio/client",
    "@temporalio/worker",
    "@temporalio/workflow",
    "ray",
    "kueue",
    "volcano",
    "vllm",
    "sglang",
    "tritonclient",
    "firecracker",
    "novnc",
    "xvfb",
    "x11vnc",
    "websockify",
    "autogen",
    "pyautogen",
    "autogen-agentchat",
    "crewai",
    "langgraph",
})

FORBIDDEN_INFRA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Kafka", re.compile(r"(?i)(?:confluentinc/|bitnami/kafka|aiokafka|confluent-kafka|\bkafka\b)")),
    ("Temporal", re.compile(r"(?i)(?:temporalio/|temporal-server|\btemporalio\b)")),
    ("Ray", re.compile(r"(?i)(?:rayproject/|\bray\s+start\b|\bray\.init\b|\bray\.remote\b)")),
    ("K8s Fair Scheduling / Manifest", re.compile(r"(?im)(?:^\s*kind:\s*(?:Deployment|StatefulSet|DaemonSet|Job|ClusterQueue|LocalQueue)\b|\bkueue\b|\bvolcano\b|\bhelm\s+(?:install|upgrade)\b)")),
    ("Self-hosted LLM / Prefix-Aware Routing", re.compile(r"(?i)(?:\bvllm\b|\bsglang\b|\btritonserver\b|prefix_aware_rout(?:er|ing))")),
    ("Firecracker", re.compile(r"(?i)(?:\bfirecracker\b|\bfirectl\b)")),
    ("Browser GUI Sandbox", re.compile(r"(?i)(?:\bnovnc\b|\bxvfb\b|\bx11vnc\b|\bwebsockify\b)")),
    ("Multi-Agent Peer Chat Framework", re.compile(r"(?i)(?:\bpyautogen\b|\bautogen\b|\bcrewai\b|\blanggraph\b)")),
)

JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[^'"]+\s+from\s+)?|require\s*\(\s*)['"]([^'"]+)['"]""",
    re.MULTILINE,
)


def _normalize_pkg_name(raw: str) -> str:
    base = re.split(r"[<>=!~;\[\s@]", raw.strip(), maxsplit=1)[0].strip().lower()
    if raw.strip().startswith("@") and "/" in raw.strip():
        return raw.strip().split("=", 1)[0].strip().lower()
    return base


def _iter_python_files(*roots: Path) -> list[Path]:
    files: list[Path] = []
    for root in roots:
        if root.exists():
            files.extend(sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts))
    return files


def test_r4_python_dependencies_forbid_prohibited_stacks() -> None:
    req_files = sorted(SERVER_DIR.glob("requirements*.txt"))
    deploy_req = REPO_ROOT / "deploy" / "ops" / "requirements.txt"
    if deploy_req.exists():
        req_files.append(deploy_req)
    assert req_files, "Expected server/requirements*.txt to exist"

    violations: list[str] = []
    for req_file in req_files:
        for lineno, raw_line in enumerate(req_file.read_text(encoding="utf-8").splitlines(), start=1):
            line = raw_line.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            pkg = _normalize_pkg_name(line)
            if pkg in FORBIDDEN_PACKAGE_NAMES:
                violations.append(f"{req_file.relative_to(REPO_ROOT)}:{lineno}: forbidden requirement {pkg!r}")
    assert not violations, "\n".join(violations)


def test_r4_node_dependencies_forbid_prohibited_stacks() -> None:
    pkg_files = [WEB_DIR / "package.json", REPO_ROOT / "deploy" / "package.json"]
    violations: list[str] = []
    for pkg_file in pkg_files:
        if not pkg_file.exists():
            continue
        data = json.loads(pkg_file.read_text(encoding="utf-8"))
        for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            deps = data.get(section) or {}
            for name in deps:
                low = name.lower()
                if low in FORBIDDEN_PACKAGE_NAMES or any(
                    low.startswith(prefix) for prefix in ("@temporalio/", "kafka", "autogen", "crewai", "langgraph")
                ):
                    violations.append(f"{pkg_file.relative_to(REPO_ROOT)} [{section}]: forbidden package {name!r}")
    assert not violations, "\n".join(violations)


def test_r4_python_ast_imports_forbid_prohibited_stacks() -> None:
    py_files = _iter_python_files(SERVER_DIR / "app", SERVER_DIR / "scripts")
    assert py_files, "Expected Python source files in server/app"

    violations: list[str] = []
    for path in py_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0].lower()
                    if top in FORBIDDEN_PYTHON_MODULES or alias.name.lower() in FORBIDDEN_PYTHON_MODULES:
                        violations.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0].lower()
                if top in FORBIDDEN_PYTHON_MODULES or node.module.lower() in FORBIDDEN_PYTHON_MODULES:
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}: from {node.module} import ...")
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                if node.value.id == "ray" and node.attr in {"init", "remote"}:
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}: ray.{node.attr}")
    assert not violations, "\n".join(violations)


def test_r4_frontend_imports_forbid_prohibited_stacks() -> None:
    src_dir = WEB_DIR / "src"
    assert src_dir.exists()
    ts_files = sorted(
        p for ext in ("*.ts", "*.tsx", "*.js", "*.mjs") for p in src_dir.rglob(ext)
    )
    assert ts_files, "Expected frontend source files in web/src"

    violations: list[str] = []
    for path in ts_files:
        text = path.read_text(encoding="utf-8")
        for match in JS_IMPORT_RE.finditer(text):
            mod = match.group(1).strip().lower()
            if mod.startswith(".") or mod.startswith("/"):
                continue
            top = mod.split("/", 1)[0]
            if mod in FORBIDDEN_PACKAGE_NAMES or top in FORBIDDEN_PACKAGE_NAMES or mod.startswith("@temporalio/"):
                violations.append(f"{path.relative_to(REPO_ROOT)}: forbidden frontend import {match.group(1)!r}")
    assert not violations, "\n".join(violations)


def test_r4_deploy_and_ci_configs_forbid_prohibited_infra() -> None:
    config_files: list[Path] = []
    config_files.extend(sorted(REPO_ROOT.glob("docker-compose*")))
    for folder in (REPO_ROOT / "deploy", REPO_ROOT / ".github" / "workflows"):
        if folder.exists():
            for p in sorted(folder.rglob("*")):
                if p.is_file() and p.suffix.lower() in {".yml", ".yaml", ".ps1", ".sh", ".py", ".mjs", ".json", ""} or p.name == "Dockerfile":
                    if "node_modules" not in p.parts:
                        config_files.append(p)

    assert config_files, "Expected deploy/CI config files"
    violations: list[str] = []
    for path in config_files:
        # Exclude test_ci_gate.py? Wait: check it too unless it's a self-referential pattern; let's scan all non-test deploy/workflow configs.
        if path.name == "test_ci_gate.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for label, pattern in FORBIDDEN_INFRA_PATTERNS:
            m = pattern.search(text)
            if m:
                violations.append(f"{path.relative_to(REPO_ROOT)}: matched forbidden {label} ({m.group(0)!r})")
    assert not violations, "\n".join(violations)

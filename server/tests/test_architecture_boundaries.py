"""Static architecture boundary tests: DAG layering, file size <= 550L, package facades, and zero legacy services."""
from __future__ import annotations

import ast
from pathlib import Path

SERVER_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = SERVER_ROOT / "app"
TESTS_ROOT = SERVER_ROOT / "tests"
MAX_FILE_LINES = 550

FORBIDDEN_PREFIXES: dict[str, tuple[str, ...]] = {
    "platform": ("app.ai", "app.domains", "app.api", "app.entrypoints"),
    "ai": ("app.domains", "app.api", "app.entrypoints"),
    "domains": ("app.api", "app.entrypoints"),
}

MANAGED_TOP_PACKAGES = ("platform", "ai", "domains", "entrypoints")
ALLOWED_APP_ROOT_PY = {"__init__.py", "main.py", "public_main.py", "config.py", "db.py"}


def _iter_managed_py_files() -> list[Path]:
    out: list[Path] = []
    for pkg in MANAGED_TOP_PACKAGES:
        base = APP_ROOT / pkg
        if base.exists():
            out.extend(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)
    return sorted(out)


def test_acyclic_layer_dependencies() -> None:
    violations: list[str] = []
    for py_file in _iter_managed_py_files():
        rel = py_file.relative_to(APP_ROOT)
        top_layer = rel.parts[0]
        banned = FORBIDDEN_PREFIXES.get(top_layer, ())
        if not banned:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module
                if any(mod == b or mod.startswith(f"{b}.") for b in banned):
                    violations.append(f"{rel} imports forbidden {mod}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    mod = alias.name
                    if any(mod == b or mod.startswith(f"{b}.") for b in banned):
                        violations.append(f"{rel} imports forbidden {mod}")
    assert not violations, "Layer dependency violations:\n" + "\n".join(violations)


def test_managed_files_respect_line_ceiling() -> None:
    oversized: list[str] = []
    for py_file in _iter_managed_py_files():
        line_count = len(py_file.read_text(encoding="utf-8-sig").splitlines())
        if line_count > MAX_FILE_LINES:
            oversized.append(f"{py_file.relative_to(APP_ROOT)}: {line_count} lines > {MAX_FILE_LINES}")
    assert not oversized, "Files exceeding 550-line ceiling:\n" + "\n".join(oversized)


def test_subpackage_init_has_docstring_and_all() -> None:
    missing: list[str] = []
    for pkg in MANAGED_TOP_PACKAGES:
        base = APP_ROOT / pkg
        if not base.exists():
            continue
        for init_file in sorted(base.rglob("__init__.py")):
            sibling_pys = [p for p in init_file.parent.glob("*.py") if p.name != "__init__.py"]
            child_pkgs = [d for d in init_file.parent.iterdir() if d.is_dir() and (d / "__init__.py").exists()]
            if not sibling_pys and not child_pkgs:
                continue
            tree = ast.parse(init_file.read_text(encoding="utf-8-sig"))
            if not ast.get_docstring(tree):
                missing.append(f"{init_file.relative_to(APP_ROOT)} missing module docstring")
            has_all = any(
                isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "__all__" for t in n.targets)
                for n in tree.body
            )
            if not has_all:
                missing.append(f"{init_file.relative_to(APP_ROOT)} missing explicit __all__")
    assert not missing, "Package facade contract violations:\n" + "\n".join(missing)


def test_legacy_services_dissolved_and_root_clean() -> None:
    assert not (APP_ROOT / "services").exists(), "Legacy app/services directory must not exist"
    root_py_names = {p.name for p in APP_ROOT.glob("*.py")}
    disallowed = sorted(root_py_names - ALLOWED_APP_ROOT_PY)
    assert not disallowed, f"Disallowed Python files at app/ root: {disallowed}"

    legacy_refs: list[str] = []
    for root in (APP_ROOT, TESTS_ROOT):
        for py_file in sorted(root.rglob("*.py")):
            if "__pycache__" in py_file.parts or py_file.name == "test_architecture_boundaries.py":
                continue
            txt = py_file.read_text(encoding="utf-8-sig")
            if "app.services" in txt:
                legacy_refs.append(str(py_file.relative_to(SERVER_ROOT)))
    assert not legacy_refs, "Residual 'app.services' references found:\n" + "\n".join(legacy_refs)

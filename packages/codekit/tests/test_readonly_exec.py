"""Tests for codekit.exec_readonly: strict git/rg allowlist, injection rejection, redaction, and repo registration."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from codekit.exec_readonly import (
    ALLOWED_BINARIES,
    ALLOWED_GIT_SUBCOMMANDS,
    run_readonly_command,
    validate_readonly_argv,
)


def _init_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev User"], cwd=str(repo_dir), check=True, capture_output=True)
    (repo_dir / "src").mkdir(exist_ok=True)
    (repo_dir / "src" / "app.py").write_text(
        "def greet(name: str) -> str:\n"
        "    return f'hello {name}'\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "feat: initial commit"], cwd=str(repo_dir), check=True, capture_output=True)


def test_allowed_git_readonly_subcommands_succeed_on_registered_repo(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    reg = {"myrepo": str(repo)}

    for argv in (
        ["git", "log", "-n", "1", "--oneline"],
        ["git", "show", "HEAD", "--stat"],
        ["git", "diff", "HEAD"],
        ["git", "blame", "src/app.py"],
        ["git", "ls-files"],
        ["git", "rev-parse", "HEAD"],
        ["git", "shortlog", "-sn", "HEAD"],
    ):
        res = run_readonly_command(repo, argv, registered_repos=reg)
        assert res["ok"] is True, f"Expected {argv} to succeed, got {res}"
        assert res["exit_code"] == 0
        assert res["truncated"] is False
        assert "error_code" not in res

    log_res = run_readonly_command(repo, ["git", "log", "-n", "1", "--oneline"], registered_repos=[repo])
    assert "initial commit" in log_res["stdout"]


def test_rg_executes_without_shell_and_scrubs_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "main.py").write_text("def hello():\n    return 1\n", encoding="utf-8")

    observed: dict[str, object] = {}

    def _fake_run(argv, **kwargs):
        observed["argv"] = list(argv)
        observed["kwargs"] = dict(kwargs)
        return subprocess.CompletedProcess(
            args=argv,
            returncode=0,
            stdout=b"main.py:1: API_KEY=sk-1234567890abcdefghijklmnop\nBearer ghp_1234567890abcdefghijklmnop\n",
            stderr=b"",
        )

    monkeypatch.setattr(subprocess, "run", _fake_run)
    res = run_readonly_command(repo, ["rg", "-n", "hello", "main.py"], registered_repos=[str(repo)])
    assert res["ok"] is True
    assert observed["argv"] == ["rg", "-n", "hello", "main.py"]
    assert observed["kwargs"]["shell"] is False
    assert Path(str(observed["kwargs"]["cwd"])).resolve() == repo.resolve()
    assert "sk-1234567890" not in res["stdout"]
    assert "ghp_1234567890" not in res["stdout"]
    assert "[REDACTED]" in res["stdout"]


@pytest.mark.parametrize(
    "bad_argv",
    [
        [],
        ["bash", "-c", "id"],
        ["sh", "-c", "ls"],
        ["python", "-c", "print(1)"],
        ["/usr/bin/git", "log"],
        ["git"],
        ["git", "status"],
        ["git", "push", "origin", "main"],
        ["git", "commit", "-m", "x"],
        ["git", "config", "--list"],
        ["git", "-c", "core.fsmonitor=id", "log"],
        ["git", "log", "-c", "core.pager=cat"],
        ["git", "log", "-c=core.pager=cat"],
        ["git", "log", "--config", "a=b"],
        ["git", "log", "--config=a=b"],
        ["git", "log", "--exec", "id"],
        ["git", "diff", "--exec=id"],
        ["git", "diff", "--upload-pack=evil"],
        ["git", "diff", "--receive-pack=evil"],
        ["git", "diff", "--output", "/tmp/out.patch"],
        ["git", "diff", "--output=/tmp/out.patch"],
        ["git", "diff", "--ext-diff"],
        ["git", "log", "-o", "/tmp/out.txt"],
        ["rg", "-o", "pattern"],
        ["rg", "--pre", "python", "pattern"],
        ["rg", "--pre=python", "pattern"],
        ["git", "-C", "/tmp", "log"],
        ["rg", "foo;id"],
        ["rg", "foo|bar"],
        ["git", "log", "|cat"],
        ["rg", "foo&id"],
        ["git", "log", ">out.txt"],
        ["rg", "foo", "<in.txt"],
        ["rg", "`id`"],
        ["rg", "$(whoami)"],
        ["git", "log", "a\x00b"],
        ["rg", "secret", ".."],
        ["rg", "secret", "../outside.py"],
        ["git", "diff", "src/../../outside.py"],
        ["git", "show", "HEAD:../secret.txt"],
        ["rg", "root", "/etc/passwd"],
        ["git", "diff", "--", "C:\\Windows\\win.ini"],
    ],
)
def test_dangerous_binaries_flags_tokens_and_traversals_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_argv: list[str]
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()

    def _forbid_exec(*_a, **_kw):
        raise AssertionError("subprocess.run must NEVER be called for rejected argv")

    monkeypatch.setattr(subprocess, "run", _forbid_exec)
    res = run_readonly_command(repo, bad_argv, registered_repos=[repo])
    assert res["ok"] is False
    assert res["exit_code"] is None
    assert res["error_code"]
    assert res["stderr"]


def test_unregistered_repo_symlink_escape_and_external_abs_path_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    other_repo = tmp_path / "other"
    repo.mkdir()
    other_repo.mkdir()
    outside_file = tmp_path / "secret.txt"
    outside_file.write_text("SECRET", encoding="utf-8")

    link = repo / "escape.txt"
    try:
        link.symlink_to(outside_file)
        has_symlink = True
    except OSError:
        has_symlink = False

    def _forbid_exec(*_a, **_kw):
        raise AssertionError("subprocess.run must NEVER be called")

    monkeypatch.setattr(subprocess, "run", _forbid_exec)

    # Unregistered repo
    r1 = run_readonly_command(repo, ["git", "log"], registered_repos=[other_repo])
    assert r1["ok"] is False and r1["error_code"] == "UNREGISTERED_REPO"

    r_empty = run_readonly_command(repo, ["git", "log"], registered_repos=[])
    assert r_empty["ok"] is False and r_empty["error_code"] == "UNREGISTERED_REPO"

    # Non-existent repo directory
    r_missing = run_readonly_command(tmp_path / "does_not_exist", ["git", "log"])
    assert r_missing["ok"] is False and r_missing["error_code"] == "INVALID_REPO_PATH"

    # External absolute path pointing outside repo
    r_ext = run_readonly_command(repo, ["rg", "SECRET", str(outside_file)], registered_repos=[repo])
    assert r_ext["ok"] is False and r_ext["error_code"] == "DISALLOWED_ARGUMENT"

    # Symlink escaping repo
    if has_symlink:
        r_sym = run_readonly_command(repo, ["rg", "SECRET", "escape.txt"], registered_repos=[repo])
        assert r_sym["ok"] is False and r_sym["error_code"] == "DISALLOWED_ARGUMENT"

    # Public constants sanity
    assert ALLOWED_BINARIES == frozenset({"git", "rg"})
    assert ALLOWED_GIT_SUBCOMMANDS == frozenset({"log", "show", "diff", "blame", "ls-files", "rev-parse", "shortlog"})
    ok, reason = validate_readonly_argv(repo, ["git", "log", "HEAD~1..HEAD"], registered_repos=[repo])
    assert ok is True and reason is None


def test_output_truncation_and_timeout_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()

    def _big_out(argv, **kwargs):
        return subprocess.CompletedProcess(
            args=argv,
            returncode=0,
            stdout=("line\n" * 500).encode("utf-8"),
            stderr=b"",
        )

    monkeypatch.setattr(subprocess, "run", _big_out)
    res = run_readonly_command(repo, ["git", "log"], max_output_bytes=256)
    assert res["ok"] is True
    assert res["truncated"] is True
    assert len(res["stdout"].encode("utf-8")) <= 256

    def _timeout(argv, **kwargs):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=1.0, output=b"partial sk-1234567890abcdefghijklmnop", stderr=b"err")

    monkeypatch.setattr(subprocess, "run", _timeout)
    t_res = run_readonly_command(repo, ["git", "log"], timeout_seconds=1.0)
    assert t_res["ok"] is False
    assert t_res["error_code"] == "TIMEOUT"
    assert "sk-1234567890" not in t_res["stdout"]

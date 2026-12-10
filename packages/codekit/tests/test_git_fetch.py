"""TDD suite for Track W3-F: Hardened repository & archive fetch (`codekit.git_fetch`)."""
from __future__ import annotations

import io
from pathlib import Path
import tarfile
import zipfile

import httpx
import pytest


def test_hardened_git_clone_enforces_exact_flags_env_and_never_executes(tmp_path: Path) -> None:
    from codekit.git_fetch import hardened_git_clone

    seen_calls: list[dict] = []

    def _fake_runner(argv, *, env, cwd, timeout):
        seen_calls.append({"argv": list(argv), "env": dict(env), "cwd": cwd, "timeout": timeout})
        if argv[:2] == ["git", "clone"]:
            dest = Path(argv[-1])
            dest.mkdir(parents=True, exist_ok=True)
            (dest / ".git").mkdir(exist_ok=True)
            (dest / "README.md").write_text("# Demo Repo\nSafe content.\n", encoding="utf-8")
            (dest / "setup.py").write_text("raise SystemExit('MUST NEVER EXECUTE')\n", encoding="utf-8")
            return 0, "", ""
        if "rev-parse" in argv:
            return 0, "a" * 40 + "\n", ""
        return 0, "", ""

    def _public_resolver(host: str, port: int):
        return ("140.82.112.4",)

    dest = tmp_path / "repo-clone"
    res = hardened_git_clone(
        "https://github.com/Lueyu/CareerPilot",
        dest,
        branch="dev",
        auth_token="ghp_secret_unit_test_123456",
        runner=_fake_runner,
        resolver=_public_resolver,
    )

    clone_call = seen_calls[0]
    argv = clone_call["argv"]
    assert argv[:2] == ["git", "clone"]
    assert "--depth" in argv and argv[argv.index("--depth") + 1] == "1"
    assert "--filter=blob:none" in argv
    assert "--no-recurse-submodules" in argv
    assert "protocol.allow=never" in argv
    assert "protocol.https.allow=always" in argv
    assert "protocol.ssh.allow=user" in argv
    assert "http.followRedirects=false" in argv
    assert "transfer.fsckObjects=true" in argv
    assert "core.symlinks=false" in argv
    assert "--" in argv
    assert argv.index("--") < argv.index("https://github.com/Lueyu/CareerPilot")

    # Token MUST NOT appear in argv; passed securely via GIT_CONFIG_* env
    assert all("ghp_secret_unit_test_123456" not in str(a) for a in argv)
    assert clone_call["env"]["GIT_LFS_SKIP_SMUDGE"] == "1"
    assert clone_call["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert clone_call["env"]["GIT_CONFIG_COUNT"] == "1"

    assert res.commit_sha == "a" * 40
    assert res.file_count == 2
    assert res.resolved_ips == ("140.82.112.4",)


def test_hardened_git_clone_rejects_dangerous_schemes_rebind_and_size_caps(tmp_path: Path) -> None:
    from codekit.git_fetch import GitFetchLimitError, GitFetchPolicyError, hardened_git_clone

    def _never_called(*_a, **_kw):
        raise AssertionError("git subprocess must NOT be spawned on blocked URLs")

    for bad_url in (
        "file:///etc/passwd",
        "ext::sh -c id",
        "git://github.com/org/repo.git",
        "http://github.com/org/repo.git",
        "https://user:pass@github.com/org/repo",
        "--upload-pack=evil",
    ):
        with pytest.raises((GitFetchPolicyError, ValueError)):
            hardened_git_clone(bad_url, tmp_path / "bad", runner=_never_called, resolver=lambda h, p: ("140.82.112.4",))

    # DNS rebinding: github.com resolving to 127.0.0.1 or 169.254.169.254 must be blocked BEFORE cloning
    for rebind_ip in ("127.0.0.1", "10.0.0.8", "169.254.169.254", "::1"):
        with pytest.raises(GitFetchPolicyError):
            hardened_git_clone(
                "https://github.com/org/repo",
                tmp_path / "rebind",
                runner=_never_called,
                resolver=lambda h, p, _ip=rebind_ip: (_ip,),
            )

    # File count cap exceeded -> cleaned up & raises GitFetchLimitError
    def _huge_runner(argv, *, env, cwd, timeout):
        if argv[:2] == ["git", "clone"]:
            dest = Path(argv[-1])
            dest.mkdir(parents=True, exist_ok=True)
            for idx in range(5):
                (dest / f"f{idx}.txt").write_text("hello", encoding="utf-8")
            return 0, "", ""
        return 0, "b" * 40, ""

    with pytest.raises(GitFetchLimitError):
        hardened_git_clone(
            "https://github.com/org/repo",
            tmp_path / "toomany",
            max_files=3,
            runner=_huge_runner,
            resolver=lambda h, p: ("140.82.112.4",),
        )


def test_hardened_archive_fetch_extracts_valid_and_blocks_zip_bombs_and_traversal(tmp_path: Path) -> None:
    from codekit.git_fetch import GitFetchLimitError, GitFetchPolicyError, hardened_archive_fetch

    # Build a valid small zip
    ok_buf = io.BytesIO()
    with zipfile.ZipFile(ok_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("proj/README.md", "# Valid Archive\n")
        zf.writestr("proj/src/app.py", "print('hello')\n")

    # Build a ZIP bomb (high compression ratio: 250 KB of zeroes compresses to < 1 KB -> > 250x ratio)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bomb.txt", b"0" * 250_000)

    # Build a Zip-slip traversal archive
    slip_buf = io.BytesIO()
    with zipfile.ZipFile(slip_buf, "w") as zf:
        zf.writestr("../../evil.txt", "pwned")

    # Build a valid .tar.gz archive
    tgz_buf = io.BytesIO()
    with tarfile.open(fileobj=tgz_buf, mode="w:gz") as tf:
        payload = b"def run():\n    return 1\n"
        info = tarfile.TarInfo("repo/main.py")
        info.size = len(payload)
        tf.addfile(info, io.BytesIO(payload))

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/ok.zip"):
            return httpx.Response(200, content=ok_buf.getvalue())
        if request.url.path.endswith("/bomb.zip"):
            return httpx.Response(200, content=bomb_buf.getvalue())
        if request.url.path.endswith("/slip.zip"):
            return httpx.Response(200, content=slip_buf.getvalue())
        if request.url.path.endswith("/ok.tar.gz"):
            return httpx.Response(200, content=tgz_buf.getvalue())
        if request.url.path.endswith("/redirect-ssrf.zip"):
            return httpx.Response(302, headers={"Location": "https://169.254.169.254/secret.zip"})
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    resolver = lambda h, p: ("140.82.112.4",)

    res_zip = hardened_archive_fetch(
        "https://github.com/org/repo/archive/ok.zip",
        tmp_path / "ok_zip",
        transport=transport,
        resolver=resolver,
    )
    assert res_zip.file_count == 2
    assert (tmp_path / "ok_zip" / "proj" / "src" / "app.py").exists()

    res_tgz = hardened_archive_fetch(
        "https://github.com/org/repo/archive/ok.tar.gz",
        tmp_path / "ok_tgz",
        transport=transport,
        resolver=resolver,
    )
    assert (tmp_path / "ok_tgz" / "repo" / "main.py").exists()

    with pytest.raises(GitFetchLimitError):
        hardened_archive_fetch(
            "https://github.com/org/repo/archive/bomb.zip",
            tmp_path / "bomb_out",
            max_expansion_ratio=20.0,
            transport=transport,
            resolver=resolver,
        )

    with pytest.raises(GitFetchPolicyError):
        hardened_archive_fetch(
            "https://github.com/org/repo/archive/slip.zip",
            tmp_path / "slip_out",
            transport=transport,
            resolver=resolver,
        )

    with pytest.raises(GitFetchPolicyError):
        hardened_archive_fetch(
            "https://github.com/org/repo/archive/redirect-ssrf.zip",
            tmp_path / "ssrf_out",
            transport=transport,
            resolver=resolver,
        )

"""TDD tests for Track W6-A Task A2: `interviewbuddy selfhost up / down / status`."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import stat

import httpx
import pytest


def test_validate_loopback_url_accepts_loopback_and_rejects_remote() -> None:
    from interviewbuddy_cli.selfhost import validate_loopback_url

    assert validate_loopback_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    assert validate_loopback_url("http://localhost:5173") == "http://localhost:5173"
    assert validate_loopback_url("http://[::1]:8000") == "http://[::1]:8000"

    for bad in (
        "https://evil.example.com",
        "http://0.0.0.0:8000",
        "http://192.168.1.25:8000",
        "ftp://127.0.0.1:8000",
        "not-a-url",
    ):
        with pytest.raises(ValueError):
            validate_loopback_url(bad)


def test_ensure_selfhost_env_writes_acl_protected_loopback_env_and_preserves_existing(tmp_path: Path) -> None:
    from interviewbuddy_cli.selfhost import ensure_selfhost_env

    env_path = tmp_path / ".env.selfhost"
    values = ensure_selfhost_env(env_path)
    assert env_path.is_file()
    raw_text = env_path.read_text(encoding="utf-8")

    assert values["DEPLOYMENT_PROFILE"] == "self_hosted"
    assert values["APP_SECURITY_PROFILE"] == "oss_local"
    assert values["PG_HOST_PORT"] == "127.0.0.1:5432"
    assert values["API_HOST_PORT"] == "127.0.0.1:8000"
    assert values["WEB_HOST_PORT"] == "127.0.0.1:5173"
    assert len(values["API_TOKEN"]) >= 32
    assert len(values["POSTGRES_PASSWORD"]) >= 24
    assert f":{values['POSTGRES_PASSWORD']}@postgres:5432/careerpilot" in values["DATABASE_URL"]
    assert len(base64.urlsafe_b64decode(values["INTERVIEWBUDDY_SECRETS_KEY"].encode("ascii"))) == 32

    for placeholder in ("careerpilot_dev", "interviewbuddy_dev", "changeme", "test-token", "your-"):
        assert placeholder not in raw_text.lower()

    if os.name != "nt":
        assert stat.S_IMODE(env_path.stat().st_mode) == 0o600

    # Preserves existing secrets & custom lines untouched across repeated calls.
    custom_line = "CUSTOM_NOTE=keep-me\n"
    env_path.write_text(raw_text + custom_line, encoding="utf-8")
    preserved = ensure_selfhost_env(env_path, hardened=True)
    assert preserved["API_TOKEN"] == values["API_TOKEN"]
    assert preserved["POSTGRES_PASSWORD"] == values["POSTGRES_PASSWORD"]
    assert preserved["CUSTOM_NOTE"] == "keep-me"
    assert env_path.read_text(encoding="utf-8").endswith(custom_line)

    hardened_path = tmp_path / ".env.hardened"
    hardened_vals = ensure_selfhost_env(hardened_path, hardened=True)
    assert hardened_vals["APP_SECURITY_PROFILE"] == "hardened"


def test_run_selfhost_up_full_loopback_flow_without_secret_leaks(tmp_path: Path) -> None:
    from interviewbuddy_cli.keychain import CredentialsFileBackend, KeychainStore
    from interviewbuddy_cli.selfhost import run_selfhost_up
    from interviewbuddy_cli.state_db import load_config

    ib_home = tmp_path / "ib_home"
    env_file = tmp_path / ".env.selfhost"
    kc = KeychainStore(backend=CredentialsFileBackend(tmp_path / "creds"))

    compose_calls: list[str] = []
    agent_calls: list[tuple[Path, str]] = []
    browser_urls: list[str] = []
    request_log: list[tuple[str, str, dict]] = []
    ready_attempts = 0
    expected_api_token: list[str] = []

    def _compose_runner() -> None:
        compose_calls.append("up")
        # ensure_selfhost_env has already created env_file before compose_runner runs.
        assert env_file.is_file()
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("API_TOKEN="):
                expected_api_token.append(line.split("=", 1)[1])

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal ready_attempts
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        request_log.append((request.method, request.url.path, body))
        if request.method == "GET" and request.url.path == "/readyz":
            ready_attempts += 1
            if ready_attempts == 1:
                return httpx.Response(503, json={"ok": False, "service": "interviewbuddy"})
            return httpx.Response(200, json={"ok": True, "service": "interviewbuddy"})
        if request.method == "POST" and request.url.path == "/api/v1/devices/pair/start":
            assert expected_api_token and request.headers.get("X-API-Token") == expected_api_token[0]
            return httpx.Response(
                200,
                json={
                    "pairing_code": "654321",
                    "expires_in_seconds": 600,
                    "cli_command": "interviewbuddy pair --code 654321",
                },
            )
        if request.method == "POST" and request.url.path == "/api/v1/devices/pair/complete":
            assert body["code"] == "654321"
            return httpx.Response(
                200,
                json={
                    "device_id": 42,
                    "workspace_id": 1,
                    "name": body["device_name"],
                    "device_token": "ib_dev_secret_pair_tok_12345",
                    "byok_sync_consented": False,
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(_handler), base_url="http://127.0.0.1:8000")
    res = run_selfhost_up(
        server_url="http://127.0.0.1:8000",
        web_url="http://127.0.0.1:5173",
        ib_home=ib_home,
        env_file=env_file,
        open_browser=True,
        compose_runner=_compose_runner,
        agent_starter=lambda home, url: agent_calls.append((home, url)) or 9876,
        browser_opener=lambda url: browser_urls.append(url) or True,
        client=client,
        keychain=kc,
        wait_seconds=5.0,
    )

    assert compose_calls == ["up"]
    assert ready_attempts == 2
    assert [r[:2] for r in request_log] == [
        ("GET", "/readyz"),
        ("GET", "/readyz"),
        ("POST", "/api/v1/devices/pair/start"),
        ("POST", "/api/v1/devices/pair/complete"),
    ]
    assert kc.get_secret("device_token") == "ib_dev_secret_pair_tok_12345"
    cfg = load_config(ib_home)
    assert cfg["server_url"] == "http://127.0.0.1:8000"
    assert cfg["device_id"] == 42
    assert cfg["workspace_id"] == 1
    assert agent_calls == [(ib_home.resolve(), "http://127.0.0.1:8000")]
    assert browser_urls == ["http://127.0.0.1:5173/onboarding"]

    assert res["ok"] is True
    assert res["paired"] is True
    assert res["agent_started"] is True
    assert res["agent_pid"] == 9876
    assert res["onboarding_url"] == "http://127.0.0.1:5173/onboarding"
    assert "mcp_stdio" in res["mcp"]
    assert res["mcp"]["http_url"] == "http://127.0.0.1:8000/mcp"
    assert "app.entrypoints.mcp_stdio" in res["mcp_instructions"]
    assert "http://127.0.0.1:8000/mcp" in res["mcp_instructions"]

    # Zero raw secret leakage in returned dict / instructions / config.toml
    serialized_res = json.dumps(res)
    config_raw = (ib_home / "config.toml").read_text(encoding="utf-8")
    for line in env_file.read_text(encoding="utf-8").splitlines():
        key, _, val = line.partition("=")
        if key in {"API_TOKEN", "POSTGRES_PASSWORD", "INTERVIEWBUDDY_SECRETS_KEY"} and val:
            assert val not in serialized_res
            assert val not in config_raw
    assert "ib_dev_secret_pair_tok_12345" not in serialized_res
    assert "ib_dev_secret_pair_tok_12345" not in config_raw


def test_run_selfhost_up_no_agent_no_browser_and_explicit_code(tmp_path: Path) -> None:
    from interviewbuddy_cli.keychain import CredentialsFileBackend, KeychainStore
    from interviewbuddy_cli.selfhost import run_selfhost_up

    ib_home = tmp_path / "ib_home"
    env_file = tmp_path / ".env.selfhost"
    kc = KeychainStore(backend=CredentialsFileBackend(tmp_path / "creds"))
    agent_calls: list[object] = []
    browser_calls: list[object] = []
    seen_paths: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        if request.url.path == "/readyz":
            return httpx.Response(200, json={"ok": True})
        if request.url.path == "/api/v1/devices/pair/complete":
            body = json.loads(request.content.decode("utf-8"))
            assert body["code"] == "998877"
            return httpx.Response(
                200,
                json={"device_id": 7, "workspace_id": 1, "name": "Manual", "device_token": "ib_dev_manual_7"},
            )
        return httpx.Response(404)

    res = run_selfhost_up(
        server_url="http://127.0.0.1:8000",
        ib_home=ib_home,
        env_file=env_file,
        pairing_code="998877",
        start_agent=False,
        open_browser=False,
        compose_runner=lambda: None,
        agent_starter=lambda h, u: agent_calls.append((h, u)),
        browser_opener=lambda u: browser_calls.append(u),
        client=httpx.Client(transport=httpx.MockTransport(_handler), base_url="http://127.0.0.1:8000"),
        keychain=kc,
    )

    assert "/api/v1/devices/pair/start" not in seen_paths
    assert agent_calls == []
    assert browser_calls == []
    assert res["agent_started"] is False
    assert res["browser_opened"] is False


def test_cli_selfhost_up_down_status_subcommands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from interviewbuddy_cli.main import main
    from interviewbuddy_cli.selfhost import ensure_selfhost_env

    proj_dir = tmp_path / "repo"
    proj_dir.mkdir()
    (proj_dir / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    ib_home = tmp_path / "ib_home"
    env_file = tmp_path / ".env.selfhost"

    commands_seen: list[tuple[list[str], str]] = []

    def _fake_cmd(argv: list[str], *, env=None, cwd=None):
        commands_seen.append((list(argv), (env or {}).get("APP_SECURITY_PROFILE", "")))
        if "ps" in argv:
            return 0, '[{"Service":"server","State":"running"}]', ""
        return 0, "", ""

    real_httpx_client = httpx.Client

    def _fake_client_factory(base_url: str, timeout: float = 10.0):
        def _handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/readyz":
                return httpx.Response(200, json={"ok": True, "service": "interviewbuddy"})
            if request.url.path == "/api/v1/devices/pair/start":
                return httpx.Response(200, json={"pairing_code": "112233"})
            if request.url.path == "/api/v1/devices/pair/complete":
                return httpx.Response(
                    200,
                    json={"device_id": 9, "workspace_id": 1, "name": "CLI-Host", "device_token": "ib_dev_cli_secret_9"},
                )
            return httpx.Response(404)

        return real_httpx_client(transport=httpx.MockTransport(_handler), base_url=base_url, timeout=timeout)

    import interviewbuddy_cli.selfhost as selfhost_mod

    monkeypatch.setattr(selfhost_mod, "_run_subprocess", _fake_cmd)
    monkeypatch.setattr(selfhost_mod.httpx, "Client", _fake_client_factory)
    monkeypatch.setenv("IB_KEYCHAIN_BACKEND", "file")

    rc_up = main(
        [
            "--ib-home",
            str(ib_home),
            "selfhost",
            "up",
            "--hardened",
            "--no-agent",
            "--no-browser",
            "--env-file",
            str(env_file),
            "--project-dir",
            str(proj_dir),
        ]
    )
    assert rc_up == 0
    assert commands_seen[0][0][:4] == ["docker", "compose", "--env-file", str(env_file.resolve())]
    assert "up" in commands_seen[0][0]
    assert commands_seen[0][1] == "hardened"

    rc_status = main(
        [
            "--ib-home",
            str(ib_home),
            "selfhost",
            "status",
            "--env-file",
            str(env_file),
            "--project-dir",
            str(proj_dir),
        ]
    )
    assert rc_status == 0
    assert any("ps" in cmd for cmd, _ in commands_seen)

    rc_down = main(
        [
            "--ib-home",
            str(ib_home),
            "selfhost",
            "down",
            "--env-file",
            str(env_file),
            "--project-dir",
            str(proj_dir),
        ]
    )
    assert rc_down == 0
    assert any("down" in cmd for cmd, _ in commands_seen)

    out = capsys.readouterr().out
    assert "http://127.0.0.1:8000/mcp" in out
    env_vals = ensure_selfhost_env(env_file)
    for secret_key in ("API_TOKEN", "POSTGRES_PASSWORD", "INTERVIEWBUDDY_SECRETS_KEY"):
        assert env_vals[secret_key] not in out
    assert "ib_dev_cli_secret_9" not in out


def test_restrict_private_path_fails_closed_without_powershell_on_windows(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from interviewbuddy_cli import selfhost

    target = tmp_path / "secret.env"
    target.write_text("API_TOKEN=secret\n", encoding="utf-8")
    monkeypatch.setattr(selfhost.os, "name", "nt")
    monkeypatch.setattr(selfhost.shutil, "which", lambda _name: None)
    monkeypatch.delenv("SystemRoot", raising=False)
    with pytest.raises(RuntimeError, match="PowerShell"):
        selfhost._restrict_private_path(target)

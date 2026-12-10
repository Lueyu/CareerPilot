"""TDD suite for Track W3-F: 3-step auth ladder (`interviewbuddy_cli.auth_ladder`)."""
from __future__ import annotations

import os
from pathlib import Path
import httpx


def test_auth_ladder_step1_gh_cli_and_git_credential_helper(tmp_path: Path) -> None:
    from interviewbuddy_cli.auth_ladder import resolve_git_auth

    cred_file = tmp_path / "credentials"

    # 1a. gh auth token succeeds zero-touch
    def _gh_runner(argv, *, input_text=None, timeout=5):
        if argv[:3] == ["gh", "auth", "token"]:
            return 0, "gho_from_gh_cli_123456\n", ""
        raise AssertionError(f"Unexpected command {argv}")

    res_gh = resolve_git_auth("github.com", credentials_path=cred_file, runner=_gh_runner)
    assert res_gh.ok is True
    assert res_gh.method == "gh_cli"
    assert res_gh.token == "gho_from_gh_cli_123456"

    # 1b. gh unavailable -> git credential fill returns existing credential
    def _helper_runner(argv, *, input_text=None, timeout=5):
        if argv[0] == "gh":
            return 1, "", "not logged in"
        if argv[:2] == ["git", "credential"] and argv[2] == "fill":
            assert "host=gitlab.com" in (input_text or "")
            return 0, "protocol=https\nhost=gitlab.com\nusername=oauth2\npassword=glpat_saved_helper_tok\n", ""
        return 1, "", ""

    res_helper = resolve_git_auth("gitlab.com", credentials_path=cred_file, runner=_helper_runner)
    assert res_helper.ok is True
    assert res_helper.method == "git_credential"
    assert res_helper.token == "glpat_saved_helper_tok"


def test_auth_ladder_step2_github_device_flow_awaits_user_and_persists_0600(tmp_path: Path, monkeypatch) -> None:
    from interviewbuddy_cli.auth_ladder import load_saved_credentials, resolve_git_auth

    cred_file = tmp_path / "credentials"
    seen_statuses: list[dict] = []
    poll_count = 0
    now_t = [0.0]

    def _clock() -> float:
        return now_t[0]

    def _sleep(sec: float) -> None:
        now_t[0] += sec

    def _no_local_runner(argv, *, input_text=None, timeout=5):
        return 1, "", "none"

    def _device_handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_count
        if str(request.url) == "https://github.com/login/device/code":
            return httpx.Response(
                200,
                json={
                    "device_code": "dev_code_999",
                    "user_code": "WDJB-MJHT",
                    "verification_uri": "https://github.com/login/device",
                    "expires_in": 900,
                    "interval": 5,
                },
            )
        if str(request.url) == "https://github.com/login/oauth/access_token":
            poll_count += 1
            if poll_count == 1:
                return httpx.Response(200, json={"error": "authorization_pending"})
            if poll_count == 2:
                return httpx.Response(200, json={"error": "slow_down"})
            return httpx.Response(200, json={"access_token": "gho_device_flow_token_789", "token_type": "bearer"})
        return httpx.Response(404)

    chmod_calls: list[tuple[Path, int]] = []
    real_chmod = os.chmod

    def _spy_chmod(path, mode):
        chmod_calls.append((Path(path), mode))
        real_chmod(path, mode)

    monkeypatch.setattr(os, "chmod", _spy_chmod)

    res = resolve_git_auth(
        "github.com",
        credentials_path=cred_file,
        runner=_no_local_runner,
        transport=httpx.MockTransport(_device_handler),
        status_callback=lambda payload: seen_statuses.append(dict(payload)),
        sleep_fn=_sleep,
        clock_fn=_clock,
    )
    assert res.ok is True
    assert res.method == "device_flow"
    assert res.token == "gho_device_flow_token_789"
    assert poll_count == 3
    assert seen_statuses[0]["status"] == "awaiting_user_auth"
    assert seen_statuses[0]["user_code"] == "WDJB-MJHT"
    assert seen_statuses[0]["verification_uri"] == "https://github.com/login/device"

    # Saved locally with 0600 permissions (credential helper unavailable -> ~/.interviewbuddy/credentials)
    assert cred_file.exists()
    assert any(p == cred_file and mode == 0o600 for p, mode in chmod_calls)
    if os.name != "nt":
        assert (cred_file.stat().st_mode & 0o777) == 0o600
    assert load_saved_credentials(cred_file)["github.com"] == "gho_device_flow_token_789"


def test_auth_ladder_step2_expired_and_step3_local_pat_fallback(tmp_path: Path, monkeypatch) -> None:
    from interviewbuddy_cli.auth_ladder import load_saved_credentials, resolve_git_auth

    cred_file = tmp_path / "credentials"
    now_t = [0.0]

    def _no_local_runner(argv, *, input_text=None, timeout=5):
        return 1, "", ""

    def _expired_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://github.com/login/device/code":
            return httpx.Response(
                200,
                json={
                    "device_code": "dev_exp",
                    "user_code": "EXP1-0001",
                    "verification_uri": "https://github.com/login/device",
                    "expires_in": 10,
                    "interval": 5,
                },
            )
        return httpx.Response(200, json={"error": "expired_token"})

    res_exp = resolve_git_auth(
        "github.com",
        credentials_path=cred_file,
        runner=_no_local_runner,
        transport=httpx.MockTransport(_expired_handler),
        sleep_fn=lambda s: now_t.__setitem__(0, now_t[0] + s),
        clock_fn=lambda: now_t[0],
    )
    assert res_exp.ok is False
    assert res_exp.status == "expired"

    # Step 3: Local-only PAT fallback (e.g., Gitee host where Device Flow doesn't apply)
    seen_pat_prompts: list[dict] = []

    def _pat_cb(prompt_info):
        seen_pat_prompts.append(dict(prompt_info))
        return "gitee_local_pat_secret_123"

    res_pat = resolve_git_auth(
        "gitee.com",
        credentials_path=cred_file,
        runner=_no_local_runner,
        pat_callback=_pat_cb,
    )
    assert res_pat.ok is True
    assert res_pat.method == "local_pat"
    assert res_pat.token == "gitee_local_pat_secret_123"
    assert "gitee.com" in seen_pat_prompts[0]["pat_create_url"]
    assert load_saved_credentials(cred_file)["gitee.com"] == "gitee_local_pat_secret_123"

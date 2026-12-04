"""Tests for pluggable Google / WeChat / GitHub OAuth 2.0 + PKCE flows and account linking."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.config import get_settings
from app.main import app
from app.models.auth import AuthAccount, AuthSession, AuthThrottle, OAuthState, UserIdentity
from app.platform.auth import oauth as oauth_providers


@pytest_asyncio.fixture
async def clean_oauth(db_session, monkeypatch):
    await db_session.execute(delete(OAuthState))
    await db_session.execute(delete(UserIdentity))
    await db_session.execute(delete(AuthSession))
    await db_session.execute(delete(AuthAccount))
    await db_session.execute(delete(AuthThrottle))
    await db_session.commit()
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
    await db_session.rollback()
    await db_session.execute(delete(OAuthState))
    await db_session.execute(delete(UserIdentity))
    await db_session.execute(delete(AuthSession))
    await db_session.execute(delete(AuthAccount))
    await db_session.execute(delete(AuthThrottle))
    await db_session.commit()


@pytest.mark.asyncio
async def test_providers_endpoint_hides_unconfigured_and_exposes_configured(db_session, clean_oauth, monkeypatch):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        r0 = await client.get("/api/v1/auth/providers")
        assert r0.status_code == 200
        assert r0.json()["oauth"] == []

        monkeypatch.setenv("GOOGLE_CLIENT_ID", "gid-123")
        monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "gsec-456")
        monkeypatch.setenv("WECHAT_APP_ID", "wx-app-1")
        monkeypatch.setenv("WECHAT_APP_SECRET", "wx-sec-2")
        get_settings.cache_clear()

        r1 = await client.get("/api/v1/auth/providers")
        assert r1.status_code == 200
        ids = [item["id"] for item in r1.json()["oauth"]]
        assert ids == ["google", "wechat"]
        wx = next(item for item in r1.json()["oauth"] if item["id"] == "wechat")
        assert wx["flow"] == "qr"


@pytest.mark.asyncio
async def test_google_and_wechat_oauth_pkce_auto_register_login_link_and_anti_lockout(
    db_session, clean_oauth, monkeypatch
):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "gid-123")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "gsec-456")
    monkeypatch.setenv("WECHAT_APP_ID", "wx-app-1")
    monkeypatch.setenv("WECHAT_APP_SECRET", "wx-sec-2")
    get_settings.cache_clear()

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            return httpx.Response(200, json={"access_token": "google_tok_1"})
        if url.startswith("https://openidconnect.googleapis.com/v1/userinfo"):
            return httpx.Response(
                200,
                json={"sub": "g-sub-999", "email": "ada@example.com", "name": "Ada Lovelace", "picture": "https://img/a.png"},
            )
        if url.startswith("https://api.weixin.qq.com/sns/oauth2/access_token"):
            return httpx.Response(200, json={"access_token": "wx_tok_1", "openid": "wx-open-7", "unionid": "wx-union-7"})
        if url.startswith("https://api.weixin.qq.com/sns/userinfo"):
            return httpx.Response(200, json={"nickname": "微信用户Ada", "unionid": "wx-union-7"})
        return httpx.Response(404)

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(mock_handler))
    orig_complete = oauth_providers.complete_oauth_callback

    async def patched_complete(session, provider, **kwargs):
        kwargs["http_client"] = mock_client
        return await orig_complete(session, provider, **kwargs)

    from app.api.v1 import auth as auth_router_mod

    monkeypatch.setattr(auth_router_mod, "complete_oauth_callback", patched_complete)

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000", follow_redirects=False) as client:
            # 1. Start Google OAuth -> JSON payload with PKCE authorize URL
            start = await client.get("/api/v1/auth/oauth/google/start?format=json")
            assert start.status_code == 200
            start_data = start.json()
            assert "code_challenge=" in start_data["authorize_url"]
            state = start_data["state"]

            # 2. Callback creates first account -> isolated u-* workspace (is_owner=False) -> redirects to /onboarding
            cb = await client.get(f"/api/v1/auth/oauth/google/callback?code=fake_code&state={state}")
            assert cb.status_code == 302
            assert cb.headers["location"] == "/onboarding"
            assert "cp_session" in cb.cookies

            # State replay must fail (redirect back with oauth_error)
            replay = await client.get(f"/api/v1/auth/oauth/google/callback?code=fake_code&state={state}")
            assert replay.status_code == 302
            assert "oauth_error" in replay.headers["location"]

            # Check /auth/me shows Google identity + non-owner u-* workspace + has_password=False
            me = await client.get("/api/v1/auth/me")
            assert me.status_code == 200
            assert me.json()["is_owner"] is False
            assert me.json()["workspace"]["slug"].startswith("u-")
            assert me.json()["account"]["has_password"] is False
            assert me.json()["identities"][0]["provider"] == "google"

            # Anti-lockout: cannot unlink Google while no password & no other provider
            cant_unlink = await client.delete("/api/v1/auth/identities/google")
            assert cant_unlink.status_code == 400

            # 3. Link WeChat to same account
            wx_start = await client.get("/api/v1/auth/oauth/wechat/start?intent=link&format=json")
            assert wx_start.status_code == 200
            wx_qs = parse_qs(urlsplit(wx_start.json()["authorize_url"]).query)
            assert wx_qs["scope"] == ["snsapi_login"]
            wx_cb = await client.get(
                f"/api/v1/auth/oauth/wechat/callback?code=wx_code&state={wx_start.json()['state']}"
            )
            assert wx_cb.status_code == 302
            assert wx_cb.headers["location"].startswith("/settings?linked=wechat")

            # Now two identities exist -> unlinking Google succeeds!
            unlink_ok = await client.delete("/api/v1/auth/identities/google")
            assert unlink_ok.status_code == 200
            ids = await client.get("/api/v1/auth/identities")
            assert [i["provider"] for i in ids.json()["linked"]] == ["wechat"]
    finally:
        await mock_client.aclose()

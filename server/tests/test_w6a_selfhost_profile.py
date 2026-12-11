"""TDD tests for Track W6-A Task A1: APP_SECURITY_PROFILE & idempotent oss_local bootstrap."""
from __future__ import annotations

import ast
from contextlib import asynccontextmanager
import hashlib
from pathlib import Path
import secrets

import pytest
from sqlalchemy import delete, func, select, text
import yaml

from app.config import get_settings
from app.models import LocalCredential, Workspace
from app.platform.auth.local_credentials import authenticate, enroll

ROOT = Path(__file__).resolve().parents[2]
SERVER_APP_ROOT = ROOT / "server" / "app"


def test_security_profile_resolution_and_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.platform.runtime import (
        VALID_SECURITY_PROFILES,
        get_profile_defaults,
        get_security_profile,
        is_oss_local_profile,
    )

    assert VALID_SECURITY_PROFILES == frozenset({"hardened", "oss_local"})

    monkeypatch.delenv("DEPLOYMENT_PROFILE", raising=False)
    monkeypatch.delenv("APP_SECURITY_PROFILE", raising=False)
    assert get_security_profile() == "hardened"
    assert is_oss_local_profile() is False
    assert get_profile_defaults().security_tier == "hardened"

    monkeypatch.setenv("APP_SECURITY_PROFILE", "hardened")
    assert get_security_profile() == "hardened"
    assert get_profile_defaults().security_tier == "hardened"

    monkeypatch.setenv("APP_SECURITY_PROFILE", "oss_local")
    with pytest.raises(ValueError, match="oss_local"):
        get_security_profile()
    with pytest.raises(ValueError, match="oss_local"):
        is_oss_local_profile()
    with pytest.raises(ValueError, match="oss_local"):
        get_profile_defaults()

    monkeypatch.setenv("DEPLOYMENT_PROFILE", "self_hosted")
    monkeypatch.delenv("APP_SECURITY_PROFILE", raising=False)
    assert get_security_profile() == "oss_local"
    assert is_oss_local_profile() is True
    assert get_profile_defaults().security_tier == "oss_local"

    monkeypatch.setenv("APP_SECURITY_PROFILE", "hardened")
    assert get_security_profile() == "hardened"
    assert is_oss_local_profile() is False
    assert get_profile_defaults().security_tier == "hardened"

    monkeypatch.setenv("APP_SECURITY_PROFILE", "insecure_magic")
    with pytest.raises(ValueError, match="APP_SECURITY_PROFILE"):
        get_security_profile()


@pytest.mark.asyncio
async def test_runtime_capabilities_reflects_security_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.platform.runtime import resolve_runtime_capabilities

    monkeypatch.setenv("DEPLOYMENT_PROFILE", "self_hosted")
    monkeypatch.delenv("APP_SECURITY_PROFILE", raising=False)
    caps_oss = await resolve_runtime_capabilities(None)
    assert caps_oss.topology == "self_hosted"
    assert caps_oss.security_tier == "oss_local"

    monkeypatch.setenv("APP_SECURITY_PROFILE", "hardened")
    caps_hardened = await resolve_runtime_capabilities(None)
    assert caps_hardened.topology == "self_hosted"
    assert caps_hardened.security_tier == "hardened"


def test_app_security_profile_confined_to_platform_runtime() -> None:
    strict_runtime_names = {"get_security_profile", "is_oss_local_profile"}
    deployment_profile_names = {"get_deployment_profile"}
    restricted_layers = {"ai", "domains", "api", "entrypoints"}
    violations: list[str] = []

    for py_file in sorted(SERVER_APP_ROOT.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        rel = py_file.relative_to(SERVER_APP_ROOT)
        if rel.parts[:2] == ("platform", "runtime"):
            continue
        src = py_file.read_text(encoding="utf-8-sig")
        if "APP_SECURITY_PROFILE" in src:
            violations.append(f"{rel}: raw APP_SECURITY_PROFILE outside app/platform/runtime/")
        is_restricted = len(rel.parts) == 1 or rel.parts[0] in restricted_layers
        if is_restricted and "DEPLOYMENT_PROFILE" in src:
            violations.append(f"{rel}: raw DEPLOYMENT_PROFILE outside app/platform/runtime/")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    if alias.name in strict_runtime_names:
                        violations.append(f"{rel}:{node.lineno} imports {alias.name}")
                    if is_restricted and alias.name in deployment_profile_names:
                        violations.append(f"{rel}:{node.lineno} imports {alias.name}")
            elif isinstance(node, ast.Name):
                if node.id in strict_runtime_names:
                    violations.append(f"{rel}:{node.lineno} references {node.id}")
                if is_restricted and node.id in deployment_profile_names:
                    violations.append(f"{rel}:{node.lineno} references {node.id}")

    assert not violations, "Security profile leakage detected:\n" + "\n".join(violations)


@pytest.mark.asyncio
async def test_ensure_oss_local_bootstrap_provisions_and_enrolls_idempotently(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.platform.runtime import ensure_oss_local_bootstrap
    from app.platform.runtime.recovery_control import provision_known_installation, require_normal

    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "self_hosted")
    monkeypatch.delenv("APP_SECURITY_PROFILE", raising=False)
    monkeypatch.setattr(get_settings(), "api_token", token)

    await db_session.execute(delete(LocalCredential).where(LocalCredential.token_hash == digest))
    await db_session.execute(text("DELETE FROM recovery_control"))
    await db_session.commit()

    try:
        first = await ensure_oss_local_bootstrap(db_session)
        await db_session.commit()
        assert first is True

        generation = await require_normal(db_session)
        assert len(generation) == 32

        rows = (
            await db_session.scalars(select(LocalCredential).where(LocalCredential.token_hash == digest))
        ).all()
        assert len(rows) == 1
        assert rows[0].kind == "OWNER"
        assert rows[0].workspace_id is None

        principal = await authenticate(token)
        assert principal.is_owner is True
        assert principal.workspace_id is None

        personal_count = await db_session.scalar(
            select(func.count()).select_from(Workspace).where(Workspace.slug == "personal")
        )
        assert personal_count == 1

        # Second call is cleanly idempotent without duplicate rows or errors.
        second = await ensure_oss_local_bootstrap(db_session)
        await db_session.commit()
        assert second is True
        rows_after = (
            await db_session.scalars(select(LocalCredential).where(LocalCredential.token_hash == digest))
        ).all()
        assert len(rows_after) == 1
    finally:
        await db_session.rollback()
        await db_session.execute(delete(LocalCredential).where(LocalCredential.token_hash == digest))
        await db_session.execute(text("DELETE FROM recovery_control"))
        await provision_known_installation(db_session)
        await db_session.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["restore", "version", "identity"])
async def test_ensure_oss_local_bootstrap_never_reclassifies_restore_or_tampered_db(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    fault: str,
) -> None:
    from app.platform.runtime import ensure_oss_local_bootstrap
    from app.platform.runtime.recovery_control import RecoveryBlocked, provision_known_installation

    monkeypatch.setenv("DEPLOYMENT_PROFILE", "self_hosted")
    monkeypatch.delenv("APP_SECURITY_PROFILE", raising=False)
    await db_session.execute(text("DELETE FROM recovery_control"))
    if fault == "restore":
        await db_session.execute(
            text(
                "INSERT INTO recovery_control(id,version,restore_id,archive_sha256,target_database,"
                "server_address,server_port,validation_state,access_state,paid_state,credentials_state,origin) "
                "VALUES(1,1,repeat('a',32),repeat('b',64),current_database(),inet_server_addr()::text,"
                "inet_server_port(),'PENDING','QUARANTINED','BLOCKED','BLOCKED','RESTORE')"
            )
        )
    elif fault == "version":
        await db_session.execute(
            text(
                "INSERT INTO recovery_control(id,version,restore_id,archive_sha256,target_database,"
                "server_address,server_port,validation_state,access_state,paid_state,credentials_state,origin) "
                "VALUES(1,999,repeat('c',32),NULL,current_database(),inet_server_addr()::text,"
                "inet_server_port(),'KNOWN_INSTALLATION','NORMAL','NORMAL','NORMAL','INSTALLATION')"
            )
        )
    else:
        await db_session.execute(
            text(
                "INSERT INTO recovery_control(id,version,restore_id,archive_sha256,target_database,"
                "server_address,server_port,validation_state,access_state,paid_state,credentials_state,origin) "
                "VALUES(1,1,repeat('d',32),NULL,'other_restored_test',inet_server_addr()::text,"
                "inet_server_port(),'KNOWN_INSTALLATION','NORMAL','NORMAL','NORMAL','INSTALLATION')"
            )
        )
    await db_session.commit()

    try:
        with pytest.raises(RecoveryBlocked):
            await ensure_oss_local_bootstrap(db_session)
    finally:
        await db_session.rollback()
        await db_session.execute(text("DELETE FROM recovery_control"))
        await provision_known_installation(db_session)
        await db_session.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("deployment_profile", "security_profile"),
    [
        ("cloud", None),
        ("cloud", "hardened"),
        ("self_hosted", "hardened"),
    ],
)
async def test_ensure_oss_local_bootstrap_noop_under_hardened_profiles(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
    deployment_profile: str,
    security_profile: str | None,
) -> None:
    from app.platform.runtime import ensure_oss_local_bootstrap
    from app.platform.runtime.recovery_control import RecoveryBlocked, provision_known_installation, require_normal

    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    monkeypatch.setenv("DEPLOYMENT_PROFILE", deployment_profile)
    if security_profile is None:
        monkeypatch.delenv("APP_SECURITY_PROFILE", raising=False)
    else:
        monkeypatch.setenv("APP_SECURITY_PROFILE", security_profile)
    monkeypatch.setattr(get_settings(), "api_token", token)

    await db_session.execute(delete(LocalCredential).where(LocalCredential.token_hash == digest))
    await db_session.execute(text("DELETE FROM recovery_control"))
    await db_session.commit()

    try:
        ran = await ensure_oss_local_bootstrap(db_session)
        assert ran is False

        with pytest.raises(RecoveryBlocked):
            await require_normal(db_session)

        cred_row = await db_session.scalar(select(LocalCredential).where(LocalCredential.token_hash == digest))
        assert cred_row is None
    finally:
        await db_session.rollback()
        await db_session.execute(text("DELETE FROM recovery_control"))
        await provision_known_installation(db_session)
        await db_session.commit()


@pytest.mark.asyncio
async def test_ensure_oss_local_bootstrap_preserves_revoked_credential(
    db_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.platform.auth.local_credentials import revoke
    from app.platform.runtime import ensure_oss_local_bootstrap
    from app.platform.runtime.recovery_control import provision_known_installation

    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "self_hosted")
    monkeypatch.delenv("APP_SECURITY_PROFILE", raising=False)
    monkeypatch.setattr(get_settings(), "api_token", token)

    await provision_known_installation(db_session)
    cred = await enroll(db_session, token)
    await revoke(db_session, cred.id)
    await db_session.commit()

    try:
        ran = await ensure_oss_local_bootstrap(db_session)
        assert ran is True
        refreshed = await db_session.scalar(select(LocalCredential).where(LocalCredential.token_hash == digest))
        assert refreshed is not None
        assert refreshed.revoked_at is not None
    finally:
        await db_session.rollback()
        await db_session.execute(delete(LocalCredential).where(LocalCredential.token_hash == digest))
        await db_session.execute(text("DELETE FROM recovery_control"))
        await provision_known_installation(db_session)
        await db_session.commit()


@pytest.mark.asyncio
async def test_main_lifespan_calls_oss_local_bootstrap_before_require_normal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        get_settings(),
        "database_url",
        f"postgresql+asyncpg://postgres:{secrets.token_hex(24)}@127.0.0.1:5432/postgres_test",
    )
    monkeypatch.setattr(get_settings(), "api_token", secrets.token_urlsafe(32))

    from app import main

    order: list[str] = []

    @asynccontextmanager
    async def _noop_begin():
        class _Conn:
            async def run_sync(self, *_args, **_kwargs):
                order.append("create_all")

        yield _Conn()

    class _FakeEngine:
        def begin(self):
            return _noop_begin()

        async def dispose(self):
            order.append("dispose")

    async def _fake_bootstrap():
        order.append("bootstrap")
        return False

    async def _fake_require_normal():
        order.append("require_normal")
        raise main.RecoveryBlocked()

    async def _noop_async(*_args, **_kwargs):
        return None

    monkeypatch.setattr(main, "ensure_plugins_bootstrapped", lambda: None)
    monkeypatch.setattr(main, "set_device_lookup_hook", lambda _hook: None)
    monkeypatch.setattr(main, "engine", _FakeEngine())
    monkeypatch.setattr(main, "ensure_oss_local_bootstrap", _fake_bootstrap)
    monkeypatch.setattr(main, "require_normal", _fake_require_normal)
    monkeypatch.setattr(main, "close_model_clients", _noop_async)
    monkeypatch.setattr(main, "shutdown_live_exam_tasks", _noop_async)
    monkeypatch.setattr(main, "shutdown_active_generations", _noop_async)
    monkeypatch.setattr(main, "shutdown_knowledge_tasks", _noop_async)
    monkeypatch.setattr(main.mcp_http, "shutdown_mcp_http_managers", _noop_async)
    monkeypatch.setattr(main.bank, "shutdown_import_tasks", _noop_async)
    monkeypatch.setattr(main.question_generation, "shutdown_generation_tasks", _noop_async)

    async with main.lifespan(main.app):
        pass

    assert order.index("create_all") < order.index("bootstrap") < order.index("require_normal")


def test_docker_compose_selfhost_profile_defaults_and_loopback() -> None:
    raw = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    server_env = data["services"]["server"]["environment"]
    worker_env = data["services"]["worker"]["environment"]
    assert server_env["DEPLOYMENT_PROFILE"] == "${DEPLOYMENT_PROFILE:-self_hosted}"
    assert server_env["APP_SECURITY_PROFILE"] == "${APP_SECURITY_PROFILE:-oss_local}"
    assert worker_env["DEPLOYMENT_PROFILE"] == "${DEPLOYMENT_PROFILE:-self_hosted}"
    assert worker_env["APP_SECURITY_PROFILE"] == "${APP_SECURITY_PROFILE:-oss_local}"
    assert data["services"]["postgres"]["ports"] == ["${PG_HOST_PORT:-127.0.0.1:5432}:5432"]
    assert data["services"]["server"]["ports"] == ["${API_HOST_PORT:-127.0.0.1:8000}:8000"]
    assert data["services"]["web"]["ports"] == ["${WEB_HOST_PORT:-127.0.0.1:5173}:80"]

"""Tests for lossless Cloud ECS tenant isolation audit and remediation script."""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.models import (
    Exam,
    ImportSession,
    LearningTask,
    MemoryItem,
    Question,
    StudySession,
    Trace,
    User,
    Workspace,
    WorkspaceMember,
)
from app.models.auth import AuthAccount, AuthSession
from app.scripts.remediate_cloud_isolation import audit_and_remediate, build_arg_parser
from app.platform.workspace.setup import ensure_personal_workspace


@pytest_asyncio.fixture
async def clean_remediation_env(db_session):
    created_public_codes: list[str] = []
    created_private_codes: list[str] = []
    created_user_emails: list[str] = []

    async def _cleanup():
        await db_session.rollback()
        await db_session.execute(delete(AuthSession))
        await db_session.execute(delete(AuthAccount))
        await db_session.execute(delete(Workspace).where(Workspace.slug.like("u-%")))
        if created_public_codes:
            await db_session.execute(
                delete(Question).where(Question.short_code.in_(created_public_codes))
            )
        if created_private_codes:
            await db_session.execute(
                delete(Question).where(Question.short_code.in_(created_private_codes))
            )
        personal = (
            await db_session.execute(select(Workspace).where(Workspace.slug == "personal"))
        ).scalar_one_or_none()
        if personal is not None:
            personal.owner_account_id = None
            await db_session.execute(
                delete(StudySession).where(StudySession.workspace_id == personal.id)
            )
            await db_session.execute(delete(Exam).where(Exam.workspace_id == personal.id))
            await db_session.execute(
                delete(ImportSession).where(ImportSession.workspace_id == personal.id)
            )
            await db_session.execute(
                delete(MemoryItem).where(MemoryItem.workspace_id == personal.id)
            )
            await db_session.execute(
                delete(LearningTask).where(LearningTask.workspace_id == personal.id)
            )
            await db_session.execute(delete(Trace).where(Trace.workspace_id == personal.id))
            await db_session.execute(
                delete(Question).where(
                    Question.workspace_id == personal.id,
                    Question.source_type == "USER_PRIVATE",
                )
            )
        if created_user_emails:
            await db_session.execute(delete(User).where(User.email.in_(created_user_emails)))
        await db_session.execute(
            delete(User).where(User.email.like("acct-%@accounts.local.invalid"))
        )
        await db_session.commit()

    await _cleanup()
    yield {
        "public_codes": created_public_codes,
        "private_codes": created_private_codes,
        "user_emails": created_user_emails,
    }
    await _cleanup()


async def _seed_misclaimed_cloud_scenario(db_session, tracker: dict) -> dict:
    personal = await ensure_personal_workspace(db_session)
    personal_user = (
        await db_session.execute(select(User).where(User.email == "personal@local.invalid"))
    ).scalar_one()

    t_owner = datetime(2026, 11, 1, 9, 0, 0, tzinfo=timezone.utc)
    t_intruder_reg = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)
    t_intruder_act = datetime(2026, 12, 1, 12, 15, 0, tzinfo=timezone.utc)
    t_after_intruder = datetime(2026, 12, 2, 8, 0, 0, tzinfo=timezone.utc)

    # Pre-existing Owner data inside `personal`
    owner_study = StudySession(
        workspace_id=personal.id,
        title="Owner Pre-existing Study",
        created_at=t_owner,
        updated_at=t_owner,
    )
    owner_exam = Exam(
        workspace_id=personal.id,
        title="Owner Pre-existing Diagnosis",
        kind="diagnosis",
        created_at=t_owner,
    )
    owner_memory = MemoryItem(
        workspace_id=personal.id,
        mtype="CareerGoal",
        content="Target P7 Agent Architect",
        created_at=t_owner,
    )
    owner_priv_code = f"QP-OWN-{uuid4().hex[:6]}"
    tracker["private_codes"].append(owner_priv_code)
    owner_priv_q = Question(
        short_code=owner_priv_code,
        workspace_id=personal.id,
        title="Owner private question",
        topic="rag",
        source_type="USER_PRIVATE",
        created_at=t_owner,
    )
    owner_trace = Trace(
        short_code=f"TR-OWN-{uuid4().hex[:6]}",
        workspace_id=personal.id,
        kind="diagnosis_scoring",
        title="Owner trace",
        started_at=t_owner,
    )
    db_session.add_all([owner_study, owner_exam, owner_memory, owner_priv_q, owner_trace])

    # Orphaned USER_PRIVATE question with workspace_id IS NULL (created even after intruder reg!)
    orphan_code = f"QP-ORP-{uuid4().hex[:6]}"
    tracker["private_codes"].append(orphan_code)
    orphan_priv_q = Question(
        short_code=orphan_code,
        workspace_id=None,
        title="Orphaned imported private question",
        topic="harness",
        source_type="USER_PRIVATE",
        created_at=t_after_intruder,
    )

    # Public seed question with workspace_id IS NULL (must never be moved)
    seed_code = f"QS-PUB-{uuid4().hex[:6]}"
    tracker["public_codes"].append(seed_code)
    seed_pub_q = Question(
        short_code=seed_code,
        workspace_id=None,
        title="Public licensed seed question",
        topic="rag",
        source_type="PUBLIC_LICENSED",
        created_at=t_owner,
    )
    db_session.add_all([orphan_priv_q, seed_pub_q])
    await db_session.flush()

    # Simulate legacy bug: external user `intruder` claimed `personal` and reused `personal@local.invalid`
    intruder = AuthAccount(
        username="intruder",
        display_name="External Tester",
        user_id=personal_user.id,
        workspace_id=personal.id,
        is_owner=True,
        created_at=t_intruder_reg,
        updated_at=t_intruder_reg,
    )
    db_session.add(intruder)
    await db_session.flush()
    personal.owner_account_id = intruder.id

    intruder_session = AuthSession(
        token_hash=secrets.token_hex(32),
        account_id=intruder.id,
        workspace_slug="personal",
        workspace_id=personal.id,
        is_owner=True,
        auth_method="password",
        remember_me=False,
        created_at=t_intruder_reg,
        expires_at=datetime(2027, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
        last_seen_at=t_intruder_act,
    )
    intruder_study = StudySession(
        workspace_id=personal.id,
        title="Intruder Post-reg Study",
        created_at=t_intruder_act,
        updated_at=t_intruder_act,
    )
    intruder_priv_code = f"QP-INT-{uuid4().hex[:6]}"
    tracker["private_codes"].append(intruder_priv_code)
    intruder_priv_q = Question(
        short_code=intruder_priv_code,
        workspace_id=personal.id,
        title="Intruder imported question",
        topic="agent",
        source_type="USER_PRIVATE",
        created_at=t_intruder_act,
    )
    intruder_trace = Trace(
        short_code=f"TR-INT-{uuid4().hex[:6]}",
        workspace_id=personal.id,
        kind="study_chat",
        title="Intruder trace",
        started_at=t_intruder_act,
    )
    db_session.add_all([intruder_session, intruder_study, intruder_priv_q, intruder_trace])

    # Legitimate external account `alice` with unowned workspace `u-alice` (`owner_account_id=None`)
    alice_email = f"alice-{uuid4().hex[:6]}@example.test"
    tracker["user_emails"].append(alice_email)
    alice_user = User(email=alice_email, display_name="Alice")
    alice_ws = Workspace(slug="u-alice", name="Alice 的工作区", is_demo=False, owner_account_id=None)
    db_session.add_all([alice_user, alice_ws])
    await db_session.flush()
    db_session.add(WorkspaceMember(workspace_id=alice_ws.id, user_id=alice_user.id, role="owner"))
    alice = AuthAccount(
        username="alice",
        display_name="Alice",
        user_id=alice_user.id,
        workspace_id=alice_ws.id,
        is_owner=False,
        created_at=t_after_intruder,
        updated_at=t_after_intruder,
    )
    db_session.add(alice)
    await db_session.flush()
    res = {
        "personal_id": personal.id,
        "personal_user_id": personal_user.id,
        "owner_study_id": owner_study.id,
        "owner_exam_id": owner_exam.id,
        "owner_memory_id": owner_memory.id,
        "owner_priv_q_id": owner_priv_q.id,
        "owner_trace_id": owner_trace.id,
        "orphan_priv_q_id": orphan_priv_q.id,
        "orphan_priv_q_code": orphan_priv_q.short_code,
        "seed_pub_q_id": seed_pub_q.id,
        "intruder_id": intruder.id,
        "intruder_session_hash": intruder_session.token_hash,
        "intruder_study_id": intruder_study.id,
        "intruder_priv_q_id": intruder_priv_q.id,
        "intruder_trace_id": intruder_trace.id,
        "alice_id": alice.id,
        "alice_ws_id": alice_ws.id,
    }
    await db_session.commit()
    return res


@pytest.mark.asyncio
async def test_dry_run_reports_anomalies_and_performs_zero_db_mutations(
    db_session, clean_remediation_env
):
    seeded = await _seed_misclaimed_cloud_scenario(db_session, clean_remediation_env)

    report = await audit_and_remediate(
        db_session,
        apply=False,
        expected_owner_username="lueyu",
    )

    # Report must be strictly JSON-serializable
    encoded = json.dumps(report, ensure_ascii=False)
    assert encoded

    pw = report["personal_workspace"]
    assert pw["exists"] is True
    assert pw["id"] == seeded["personal_id"]
    assert pw["owner_account_id"] == seeded["intruder_id"]
    bound_usernames = [acct["username"] for acct in pw["bound_accounts"]]
    assert "intruder" in bound_usernames

    unowned = report["unowned_account_workspaces"]
    assert unowned["count"] >= 1
    assert any(item["slug"] == "u-alice" for item in unowned["items"])

    orphan_report = report["null_workspace_private_questions"]
    assert orphan_report["count"] >= 1
    assert seeded["orphan_priv_q_id"] in orphan_report["ids"]
    assert seeded["orphan_priv_q_code"] in orphan_report["short_codes"]
    assert seeded["seed_pub_q_id"] not in orphan_report["ids"]

    seed_report = report["null_workspace_seed_questions"]
    assert seed_report["count"] >= 1

    assert len(report["actions_planned"]) == 3
    assert report["actions_applied"] == []

    # Verify ZERO mutations occurred in PostgreSQL
    db_session.expire_all()
    intruder_after = await db_session.get(AuthAccount, seeded["intruder_id"])
    assert intruder_after.is_owner is True
    assert intruder_after.workspace_id == seeded["personal_id"]
    assert intruder_after.user_id == seeded["personal_user_id"]

    u_intruder = (
        await db_session.execute(select(Workspace).where(Workspace.slug == "u-intruder"))
    ).scalar_one_or_none()
    assert u_intruder is None

    assert (await db_session.get(StudySession, seeded["intruder_study_id"])).workspace_id == seeded["personal_id"]
    assert (await db_session.get(Question, seeded["orphan_priv_q_id"])).workspace_id is None
    assert (await db_session.get(Workspace, seeded["alice_ws_id"])).owner_account_id is None


@pytest.mark.asyncio
async def test_apply_lossless_split_backfill_orphan_reassign_and_idempotency(
    db_session, clean_remediation_env
):
    seeded = await _seed_misclaimed_cloud_scenario(db_session, clean_remediation_env)

    report1 = await audit_and_remediate(
        db_session,
        apply=True,
        expected_owner_username="lueyu",
    )
    assert json.dumps(report1, ensure_ascii=False)
    assert len(report1["actions_applied"]) == 3

    db_session.expire_all()

    # 1. `intruder` is demoted to non-owner and owns a dedicated `u-intruder` workspace
    u_intruder = (
        await db_session.execute(select(Workspace).where(Workspace.slug == "u-intruder"))
    ).scalar_one_or_none()
    assert u_intruder is not None
    assert u_intruder.is_demo is False
    assert u_intruder.name == "External Tester 的工作区"

    intruder = await db_session.get(AuthAccount, seeded["intruder_id"])
    assert intruder.is_owner is False
    assert intruder.workspace_id == u_intruder.id
    assert u_intruder.owner_account_id == intruder.id

    # `personal@local.invalid` stays intact for `personal`; `intruder` gets a dedicated User
    assert intruder.user_id != seeded["personal_user_id"]
    personal_member = await db_session.get(
        WorkspaceMember, (seeded["personal_id"], seeded["personal_user_id"])
    )
    assert personal_member is not None and personal_member.role == "owner"
    intruder_new_member = await db_session.get(
        WorkspaceMember, (u_intruder.id, intruder.user_id)
    )
    assert intruder_new_member is not None and intruder_new_member.role == "owner"
    intruder_personal_member = await db_session.get(
        WorkspaceMember, (seeded["personal_id"], intruder.user_id)
    )
    assert intruder_personal_member is None

    # Active AuthSession of `intruder` updated to `u-intruder` and `is_owner=False`
    sess = await db_session.get(AuthSession, seeded["intruder_session_hash"])
    assert sess.is_owner is False
    assert sess.workspace_id == u_intruder.id
    assert sess.workspace_slug == "u-intruder"

    # `personal.owner_account_id` is cleared so real Owner can claim via API_TOKEN
    personal = await db_session.get(Workspace, seeded["personal_id"])
    assert personal.owner_account_id is None

    # Only intruder's post-registration records moved to `u-intruder`
    assert (await db_session.get(StudySession, seeded["intruder_study_id"])).workspace_id == u_intruder.id
    assert (await db_session.get(Question, seeded["intruder_priv_q_id"])).workspace_id == u_intruder.id
    assert (await db_session.get(Trace, seeded["intruder_trace_id"])).workspace_id == u_intruder.id

    # Pre-existing Owner data in `personal` stays 100% untouched
    assert (await db_session.get(StudySession, seeded["owner_study_id"])).workspace_id == personal.id
    assert (await db_session.get(Exam, seeded["owner_exam_id"])).workspace_id == personal.id
    assert (await db_session.get(MemoryItem, seeded["owner_memory_id"])).workspace_id == personal.id
    assert (await db_session.get(Question, seeded["owner_priv_q_id"])).workspace_id == personal.id
    assert (await db_session.get(Trace, seeded["owner_trace_id"])).workspace_id == personal.id

    # 2. Legitimate account workspace `u-alice` has `owner_account_id` backfilled
    alice_ws = await db_session.get(Workspace, seeded["alice_ws_id"])
    assert alice_ws.owner_account_id == seeded["alice_id"]

    # 3. Orphaned USER_PRIVATE question reassigned to `personal` (not `u-intruder`), seed public question untouched
    orphan_q = await db_session.get(Question, seeded["orphan_priv_q_id"])
    assert orphan_q.workspace_id == personal.id
    seed_q = await db_session.get(Question, seeded["seed_pub_q_id"])
    assert seed_q.workspace_id is None

    # 4. Second run with `apply=True` is 100% idempotent
    report2 = await audit_and_remediate(
        db_session,
        apply=True,
        expected_owner_username="lueyu",
    )
    assert report2["actions_planned"] == []
    assert report2["actions_applied"] == []


@pytest.mark.asyncio
async def test_release_personal_from_with_existing_slug_collision_and_dedicated_user(
    db_session, clean_remediation_env
):
    personal = await ensure_personal_workspace(db_session)
    personal_id = personal.id

    # Pre-create `u-intruder` occupied by someone else to exercise `-<hex>` collision suffix
    preexisting_ws = Workspace(slug="u-intruder", name="Collision Workspace", is_demo=False)
    intruder_email = f"intruder-{uuid4().hex[:6]}@example.test"
    clean_remediation_env["user_emails"].append(intruder_email)
    intruder_user = User(email=intruder_email, display_name="Intruder Dedicated")
    db_session.add_all([preexisting_ws, intruder_user])
    await db_session.flush()
    intruder_user_id = intruder_user.id

    db_session.add(WorkspaceMember(workspace_id=personal_id, user_id=intruder_user_id, role="owner"))
    t_reg = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
    intruder = AuthAccount(
        username="intruder",
        display_name="Intruder Dedicated",
        user_id=intruder_user_id,
        workspace_id=personal_id,
        is_owner=True,
        created_at=t_reg,
        updated_at=t_reg,
    )
    db_session.add(intruder)
    await db_session.flush()
    intruder_id = intruder.id
    await db_session.commit()

    report = await audit_and_remediate(
        db_session,
        apply=True,
        release_personal_from="INTRUDER",
    )
    assert len(report["actions_applied"]) == 1

    db_session.expire_all()
    intruder_after = await db_session.get(AuthAccount, intruder_id)
    assert intruder_after.is_owner is False
    assert intruder_after.user_id == intruder_user_id
    new_ws = await db_session.get(Workspace, intruder_after.workspace_id)
    assert new_ws is not None
    assert new_ws.slug.startswith("u-intruder-")
    assert new_ws.owner_account_id == intruder_id

    # Removed from `personal` WorkspaceMember since `intruder_user` is dedicated
    assert await db_session.get(WorkspaceMember, (personal_id, intruder_user_id)) is None
    assert await db_session.get(WorkspaceMember, (new_ws.id, intruder_user_id)) is not None


def test_cli_argument_parser_defaults_to_dry_run():
    parser = build_arg_parser()
    args_default = parser.parse_args([])
    assert args_default.apply is False
    assert args_default.expected_owner_username is None
    assert args_default.release_personal_from is None

    args_apply = parser.parse_args(
        ["--apply", "--expected-owner-username", "lueyu", "--release-personal-from", "tester"]
    )
    assert args_apply.apply is True
    assert args_apply.expected_owner_username == "lueyu"
    assert args_apply.release_personal_from == "tester"

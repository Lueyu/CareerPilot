"""Lossless Cloud ECS tenant isolation audit and remediation utility.

Usage (from server/):
    python -m app.scripts.remediate_cloud_isolation --dry-run --expected-owner-username lueyu
    python -m app.scripts.remediate_cloud_isolation --apply --expected-owner-username lueyu
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import secrets
import sys
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.platform.workspace.setup import ensure_personal_workspace


async def _allocate_remediation_slug(session: AsyncSession, username: str) -> str:
    clean = re.sub(r"[^a-z0-9-]", "-", username.lower()).strip("-") or "user"
    base = f"u-{clean}"[:54]
    exists = await session.scalar(select(Workspace.id).where(Workspace.slug == base))
    if exists is None:
        return base
    for _ in range(16):
        candidate = f"{base[:46]}-{secrets.token_hex(3)}"
        if await session.scalar(select(Workspace.id).where(Workspace.slug == candidate)) is None:
            return candidate
    return f"u-{secrets.token_hex(8)}"


def _should_release_from_personal(
    acct: AuthAccount,
    *,
    expected_owner_username: str | None,
    release_personal_from: str | None,
) -> bool:
    uname = (acct.username or "").strip().lower()
    if release_personal_from and uname == release_personal_from.strip().lower():
        return True
    if expected_owner_username and uname != expected_owner_username.strip().lower():
        return True
    return False


async def audit_and_remediate(
    session: AsyncSession,
    *,
    apply: bool = False,
    expected_owner_username: str | None = None,
    release_personal_from: str | None = None,
) -> dict[str, Any]:
    """Audit cloud account/workspace isolation state and optionally apply lossless fixes."""
    personal = (
        await session.execute(select(Workspace).where(Workspace.slug == "personal"))
    ).scalar_one_or_none()

    bound_to_personal: list[AuthAccount] = []
    if personal is not None:
        rows = (
            await session.scalars(
                select(AuthAccount)
                .where(
                    (AuthAccount.workspace_id == personal.id)
                    | (AuthAccount.id == personal.owner_account_id)
                )
                .order_by(AuthAccount.id)
            )
        ).all()
        seen_ids: set[int] = set()
        for r in rows:
            if r.id not in seen_ids:
                seen_ids.add(r.id)
                bound_to_personal.append(r)

    release_targets: list[AuthAccount] = []
    if personal is not None:
        for acct in bound_to_personal:
            if _should_release_from_personal(
                acct,
                expected_owner_username=expected_owner_username,
                release_personal_from=release_personal_from,
            ):
                release_targets.append(acct)
    release_ids = {a.id for a in release_targets}

    # Legitimate account workspaces missing `owner_account_id`
    acct_ws_rows = (
        await session.execute(
            select(Workspace, AuthAccount)
            .join(AuthAccount, AuthAccount.workspace_id == Workspace.id)
            .where(
                Workspace.is_demo.is_(False),
                Workspace.owner_account_id.is_(None),
            )
            .order_by(Workspace.id)
        )
    ).all()

    unowned_pairs: list[tuple[Workspace, AuthAccount]] = []
    for ws, acct in acct_ws_rows:
        if acct.id in release_ids:
            continue
        if ws.slug == "personal":
            if (
                expected_owner_username
                and acct.username.lower() == expected_owner_username.strip().lower()
                and acct.is_owner
            ):
                unowned_pairs.append((ws, acct))
            continue
        unowned_pairs.append((ws, acct))

    orphan_priv_qs = list(
        (
            await session.scalars(
                select(Question)
                .where(
                    Question.workspace_id.is_(None),
                    Question.source_type == "USER_PRIVATE",
                )
                .order_by(Question.id)
            )
        ).all()
    )

    seed_null_count = int(
        (
            await session.scalar(
                select(func.count(Question.id)).where(
                    Question.workspace_id.is_(None),
                    Question.source_type.in_(("PUBLIC_LICENSED", "PUBLIC")),
                )
            )
        )
        or 0
    )

    actions_planned: list[dict[str, Any]] = []
    for acct in release_targets:
        actions_planned.append(
            {
                "kind": "release_personal_workspace",
                "account_id": acct.id,
                "username": acct.username,
                "personal_workspace_id": personal.id if personal else None,
            }
        )
    if unowned_pairs:
        actions_planned.append(
            {
                "kind": "backfill_workspace_owner",
                "count": len(unowned_pairs),
                "workspaces": [ws.slug for ws, _ in unowned_pairs],
            }
        )
    if orphan_priv_qs:
        actions_planned.append(
            {
                "kind": "reassign_orphan_private_questions",
                "count": len(orphan_priv_qs),
                "question_ids": [q.id for q in orphan_priv_qs],
            }
        )

    actions_applied: list[dict[str, Any]] = []

    if apply and actions_planned:
        # 1. Release misclaimed accounts from `personal` FIRST (before orphan reassignment!)
        if personal is not None and release_targets:
            for acct in release_targets:
                new_slug = await _allocate_remediation_slug(session, acct.username)
                new_ws = Workspace(
                    slug=new_slug,
                    name=f"{acct.display_name} 的工作区",
                    is_demo=False,
                    owner_account_id=acct.id,
                )
                session.add(new_ws)
                await session.flush()

                acct_user = await session.get(User, acct.user_id)
                if acct_user is None or acct_user.email == "personal@local.invalid":
                    dedicated_user = User(
                        email=f"acct-{secrets.token_hex(8)}@accounts.local.invalid",
                        display_name=acct.display_name,
                    )
                    session.add(dedicated_user)
                    await session.flush()
                    acct.user_id = dedicated_user.id
                else:
                    other_refs = int(
                        (
                            await session.scalar(
                                select(func.count(AuthAccount.id)).where(
                                    AuthAccount.user_id == acct.user_id,
                                    AuthAccount.id != acct.id,
                                )
                            )
                        )
                        or 0
                    )
                    if other_refs == 0:
                        await session.execute(
                            delete(WorkspaceMember).where(
                                WorkspaceMember.workspace_id == personal.id,
                                WorkspaceMember.user_id == acct.user_id,
                            )
                        )

                existing_member = await session.get(WorkspaceMember, (new_ws.id, acct.user_id))
                if existing_member is None:
                    session.add(
                        WorkspaceMember(
                            workspace_id=new_ws.id,
                            user_id=acct.user_id,
                            role="owner",
                        )
                    )

                cutoff = acct.created_at
                moved_counts: dict[str, int] = {}
                if cutoff is not None:
                    for model_cls, label, ts_col in (
                        (StudySession, "study_sessions", StudySession.created_at),
                        (Exam, "exams", Exam.created_at),
                        (ImportSession, "import_sessions", ImportSession.created_at),
                        (MemoryItem, "memory_items", MemoryItem.created_at),
                        (LearningTask, "learning_tasks", LearningTask.created_at),
                        (Trace, "traces", Trace.started_at),
                    ):
                        res = await session.execute(
                            update(model_cls)
                            .where(
                                model_cls.workspace_id == personal.id,
                                ts_col >= cutoff,
                            )
                            .values(workspace_id=new_ws.id)
                        )
                        moved_counts[label] = int(res.rowcount or 0)

                    q_res = await session.execute(
                        update(Question)
                        .where(
                            Question.workspace_id == personal.id,
                            Question.source_type == "USER_PRIVATE",
                            Question.created_at >= cutoff,
                        )
                        .values(workspace_id=new_ws.id)
                    )
                    moved_counts["private_questions"] = int(q_res.rowcount or 0)

                acct.workspace_id = new_ws.id
                acct.is_owner = False
                await session.execute(
                    update(AuthSession)
                    .where(AuthSession.account_id == acct.id)
                    .values(
                        workspace_id=new_ws.id,
                        workspace_slug=new_ws.slug,
                        is_owner=False,
                    )
                )
                if personal.owner_account_id == acct.id:
                    personal.owner_account_id = None

                actions_applied.append(
                    {
                        "kind": "release_personal_workspace",
                        "account_id": acct.id,
                        "username": acct.username,
                        "new_workspace_id": new_ws.id,
                        "new_workspace_slug": new_ws.slug,
                        "moved_counts": moved_counts,
                    }
                )

        # 2. Backfill `owner_account_id` on legitimate account workspaces
        if unowned_pairs:
            for ws, acct in unowned_pairs:
                ws.owner_account_id = acct.id
            actions_applied.append(
                {
                    "kind": "backfill_workspace_owner",
                    "count": len(unowned_pairs),
                    "workspaces": [ws.slug for ws, _ in unowned_pairs],
                }
            )

        # 3. Reassign orphaned `USER_PRIVATE` questions (`workspace_id IS NULL`) back to `personal`
        if orphan_priv_qs:
            target_personal = personal or await ensure_personal_workspace(session)
            orphan_ids = [q.id for q in orphan_priv_qs]
            await session.execute(
                update(Question)
                .where(Question.id.in_(orphan_ids))
                .values(workspace_id=target_personal.id)
            )
            actions_applied.append(
                {
                    "kind": "reassign_orphan_private_questions",
                    "count": len(orphan_ids),
                    "target_workspace_id": target_personal.id,
                    "question_ids": orphan_ids,
                }
            )

        await session.commit()

    return {
        "apply": apply,
        "personal_workspace": {
            "exists": personal is not None,
            "id": personal.id if personal is not None else None,
            "owner_account_id": personal.owner_account_id if personal is not None else None,
            "bound_accounts": [
                {
                    "id": a.id,
                    "username": a.username,
                    "is_owner": bool(a.is_owner),
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                }
                for a in bound_to_personal
            ],
        },
        "unowned_account_workspaces": {
            "count": len(unowned_pairs),
            "items": [
                {
                    "id": ws.id,
                    "slug": ws.slug,
                    "account_id": acct.id,
                    "username": acct.username,
                }
                for ws, acct in unowned_pairs
            ],
        },
        "null_workspace_private_questions": {
            "count": len(orphan_priv_qs),
            "ids": [q.id for q in orphan_priv_qs],
            "short_codes": [q.short_code for q in orphan_priv_qs],
        },
        "null_workspace_seed_questions": {
            "count": seed_null_count,
        },
        "actions_planned": actions_planned,
        "actions_applied": actions_applied,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit and losslessly remediate Cloud ECS tenant workspace isolation."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        dest="apply",
        action="store_false",
        default=False,
        help="Inspect and output JSON audit report without modifying the database (default).",
    )
    mode.add_argument(
        "--apply",
        dest="apply",
        action="store_true",
        help="Apply lossless remediation actions in a single transaction.",
    )
    parser.add_argument(
        "--expected-owner-username",
        type=str,
        default=None,
        help="Expected real Owner username; any other account bound to `personal` will be split out.",
    )
    parser.add_argument(
        "--release-personal-from",
        type=str,
        default=None,
        help="Explicitly release `personal` from a specific misbound username.",
    )
    return parser


async def _cli_main(argv: list[str] | None = None) -> int:
    from app.config import get_settings
    from app.db import SessionLocal

    get_settings().require_secure_personal_startup()
    args = build_arg_parser().parse_args(argv)
    async with SessionLocal() as session:
        report = await audit_and_remediate(
            session,
            apply=bool(args.apply),
            expected_owner_username=args.expected_owner_username,
            release_personal_from=args.release_personal_from,
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_cli_main(sys.argv[1:])))

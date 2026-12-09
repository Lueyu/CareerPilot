"""CLI for Owner issuance, listing, and revocation of Developer Access Tokens.

Usage (from server/):
    python -m app.scripts.dev_tokens issue --note "Lueyu local dev" --days 90
    python -m app.scripts.dev_tokens list
    python -m app.scripts.dev_tokens revoke --id 1
"""
from __future__ import annotations

import argparse
import asyncio
import json

from app.db import SessionLocal
from app.platform.auth.developer_tokens import (
    issue_developer_token,
    list_developer_tokens,
    revoke_developer_token,
)


async def _run(args: argparse.Namespace) -> int:
    async with SessionLocal() as session:
        if args.cmd == "issue":
            row, raw = await issue_developer_token(
                session,
                note=args.note or "",
                days=args.days,
                for_username=args.for_user,
            )
            await session.commit()
            print(
                json.dumps(
                    {
                        "id": row.id,
                        "token": raw,
                        "token_prefix": row.token_prefix,
                        "note": row.note,
                        "expires_at": row.expires_at.isoformat(),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        if args.cmd == "list":
            items = await list_developer_tokens(session)
            print(json.dumps({"items": items}, ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "revoke":
            res = await revoke_developer_token(session, args.id)
            await session.commit()
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage InterviewBuddy Developer Access Tokens")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_issue = sub.add_parser("issue", help="Issue a new developer access token")
    p_issue.add_argument("--note", default="", help="Human-readable label")
    p_issue.add_argument("--days", type=int, default=90, help="Validity in days (1-365)")
    p_issue.add_argument("--for-user", default=None, help="Optional username to pre-bind")

    sub.add_parser("list", help="List issued developer tokens")

    p_rev = sub.add_parser("revoke", help="Revoke a developer token immediately")
    p_rev.add_argument("--id", type=int, required=True, help="Token ID to revoke")

    raise SystemExit(asyncio.run(_run(parser.parse_args())))


if __name__ == "__main__":
    main()

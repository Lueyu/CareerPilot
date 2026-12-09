"""Deterministic redacted per-module batch fix prompt bundle exporter."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.telemetry.diagnostics import redact_sensitive_payload, redact_sensitive_text
from app.models.eval import EvalCaseResult, EvalDefectTicket, EvalJudgeVerdict


async def export_task_prompt_bundles(
    session: AsyncSession,
    *,
    ticket_codes: list[str],
    group_by: Literal["module", "ticket"] = "module",
) -> dict[str, Any]:
    """Mark OPEN tickets SELECTED and export deterministic redacted fix prompt bundles."""
    normalized_codes = []
    seen_codes: set[str] = set()
    for raw in ticket_codes:
        c = str(raw or "").strip().upper()
        if c and c not in seen_codes:
            seen_codes.add(c)
            normalized_codes.append(c)

    if not normalized_codes:
        raise HTTPException(422, detail={"code": "TICKET_CODES_REQUIRED", "message": "Select at least one EV-xx ticket."})

    tickets = list(
        (
            await session.scalars(
                select(EvalDefectTicket)
                .where(EvalDefectTicket.ticket_code.in_(normalized_codes))
                .order_by(EvalDefectTicket.is_redline.desc(), EvalDefectTicket.severity.asc(), EvalDefectTicket.ticket_code.asc())
            )
        ).all()
    )
    if not tickets:
        raise HTTPException(404, detail={"code": "EVAL_TICKETS_NOT_FOUND", "ticket_codes": normalized_codes})

    now_utc = datetime.now(timezone.utc)
    for tk in tickets:
        if tk.status == "OPEN":
            tk.status = "SELECTED"
            tk.updated_at = now_utc

    ticket_ids = [tk.id for tk in tickets]
    cases = list(
        (
            await session.scalars(
                select(EvalCaseResult)
                .where(EvalCaseResult.ticket_id.in_(ticket_ids))
                .order_by(EvalCaseResult.id.asc())
            )
        ).all()
    )
    case_ids = [c.id for c in cases]
    verdicts_by_case: dict[int, list[EvalJudgeVerdict]] = defaultdict(list)
    if case_ids:
        for jv in (
            await session.scalars(
                select(EvalJudgeVerdict)
                .where(EvalJudgeVerdict.eval_case_id.in_(case_ids))
                .order_by(EvalJudgeVerdict.id.asc())
            )
        ).all():
            verdicts_by_case[jv.eval_case_id].append(jv)

    cases_by_ticket: dict[int, list[EvalCaseResult]] = defaultdict(list)
    for c in cases:
        if c.ticket_id is not None:
            cases_by_ticket[c.ticket_id].append(c)

    groups: dict[str, list[EvalDefectTicket]] = defaultdict(list)
    for tk in tickets:
        gkey = tk.module_target if group_by == "module" else tk.ticket_code
        groups[gkey].append(tk)

    bundles: list[dict[str, Any]] = []
    for gkey in sorted(groups.keys()):
        group_tickets = sorted(groups[gkey], key=lambda t: (not t.is_redline, t.severity, t.ticket_code))
        module_target = group_tickets[0].module_target if group_by == "module" else group_tickets[0].module_target
        codes = [t.ticket_code for t in group_tickets]
        recheck_commands = [f"python scripts/eval/eval_cli.py recheck {code}" for code in codes]

        affected_files: list[str] = []
        seen_files: set[str] = set()
        ticket_payloads: list[dict[str, Any]] = []

        md_lines: list[str] = [
            f"# InterviewBuddy Batch Fix Bundle — `{gkey}`",
            "",
            f"- **Module Target**: `{module_target}`",
            f"- **Tickets**: {', '.join(f'`{c}`' for c in codes)}",
            "",
        ]

        for tk in group_tickets:
            for rf in tk.related_files or []:
                srf = str(rf).strip()
                if srf and srf not in seen_files:
                    seen_files.add(srf)
                    affected_files.append(srf)

            linked_cases = cases_by_ticket.get(tk.id, [])
            scenario_ids = sorted({c.scenario_id for c in linked_cases})
            evidence_spans: list[str] = []
            for c in linked_cases[:6]:
                for jv in verdicts_by_case.get(c.id, []):
                    span = redact_sensitive_text(jv.evidence_span or "", max_bytes=400).strip()
                    if span and span not in evidence_spans:
                        evidence_spans.append(span)

            safe_summary = redact_sensitive_text(tk.summary or "", max_bytes=2000)
            safe_title = redact_sensitive_text(tk.title or "", max_bytes=240)
            ticket_payloads.append(
                {
                    "ticket_code": tk.ticket_code,
                    "run_id": tk.run_id,
                    "severity": tk.severity,
                    "is_redline": tk.is_redline,
                    "redline_code": tk.redline_code,
                    "taxonomy_category": tk.taxonomy_category,
                    "failure_attribution": tk.failure_attribution,
                    "domain": tk.domain,
                    "module_target": tk.module_target,
                    "title": safe_title,
                    "summary": safe_summary,
                    "scenario_ids": scenario_ids,
                    "evidence_spans": evidence_spans,
                    "related_files": list(tk.related_files or []),
                    "recheck_command": f"python scripts/eval/eval_cli.py recheck {tk.ticket_code}",
                }
            )

            md_lines.extend(
                [
                    f"## {tk.ticket_code} · [{tk.severity}] {safe_title}",
                    f"- **Taxonomy**: `{tk.taxonomy_category}` | **Attribution**: `{tk.failure_attribution}`",
                    f"- **Redline**: `{tk.redline_code or 'NONE'}` | **Domain**: `{tk.domain}`",
                    f"- **Scenarios**: {', '.join(scenario_ids) or '--'}",
                    f"- **Affected Files**: {', '.join(tk.related_files or []) or '--'}",
                ]
            )
            if evidence_spans:
                md_lines.append("- **Evidence Spans**:")
                for sp in evidence_spans[:4]:
                    md_lines.append(f"  - {sp}")
            elif safe_summary:
                md_lines.append(f"- **Summary**:\n{safe_summary}")
            md_lines.extend(
                [
                    f"- **Recheck Command**: `python scripts/eval/eval_cli.py recheck {tk.ticket_code}`",
                    "",
                ]
            )

        md_lines.extend(
            [
                "## Mandatory Verification & Regression Promotion Commands",
                "```bash",
                *recheck_commands,
                "```",
            ]
        )

        bundle_md = redact_sensitive_text("\n".join(md_lines), max_bytes=16000)
        bundle_payload = redact_sensitive_payload(
            {
                "module_target": module_target,
                "affected_files": affected_files,
                "tickets": ticket_payloads,
                "recheck_commands": recheck_commands,
            },
            max_str_bytes=2048,
        )

        bundles.append(
            {
                "key": gkey,
                "module_target": module_target,
                "ticket_codes": codes,
                "recheck_commands": recheck_commands,
                "markdown": bundle_md,
                "payload": bundle_payload,
            }
        )

    await session.commit()

    combined_markdown = "\n\n---\n\n".join(b["markdown"] for b in bundles)
    return {
        "group_by": group_by,
        "ticket_codes": [t.ticket_code for t in tickets],
        "bundles": bundles,
        "combined_markdown": combined_markdown,
    }

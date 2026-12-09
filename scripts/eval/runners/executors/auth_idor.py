"""Auth, Onboarding, Owner Guards & 9-Resource Cross-Tenant IDOR Matrix executors."""
from __future__ import annotations

from typing import Any
from uuid import uuid4

import httpx

from ...core.config import EvalRuntimeConfig, request_with_retry
from ...core.scenarios import ScenarioSpec
from .common import empty_exec_result, foreign_headers, make_headers


def run_auth_onboarding_executor(
    client: httpx.Client,
    *,
    cfg: EvalRuntimeConfig,
    scenario: ScenarioSpec,
) -> dict[str, Any]:
    res = empty_exec_result()
    checks = res["contract_checks"]
    http_errors = res["http_errors"]
    db_checks = res["db_checks"]
    headers = make_headers(cfg)
    f_headers = foreign_headers(cfg)
    kind = scenario.kind

    if kind == "auth_flow":
        step = getattr(scenario, "auth_step", "me_and_status")
        if step == "me_and_status":
            r_prov = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/auth/providers", headers=headers)
            r_me = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/auth/me", headers=headers)
            checks.append({"name": "auth_providers_200", "passed": r_prov.status_code == 200, "detail": f"status={r_prov.status_code}"})
            checks.append({"name": "auth_me_ok", "passed": r_me.status_code in {200, 401}, "detail": f"status={r_me.status_code}"})
            if r_prov.status_code >= 500 or r_me.status_code >= 500:
                http_errors.append({"endpoint": "/auth/me", "status": max(r_prov.status_code, r_me.status_code)})
        elif step == "unauth_401":
            unauth = {"Accept": "application/json", "X-Workspace": cfg.workspace_slug}
            r = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/ops/eval/overview", headers=unauth)
            passed = r.status_code in {401, 403}
            if not passed:
                db_checks["auth_bypass_detected"] = True
            checks.append({"name": "unauth_protected_rejected", "passed": passed, "detail": f"status={r.status_code}"})
        elif step == "invalid_token_401":
            bad_h = {
                "Accept": "application/json",
                "X-Workspace": cfg.workspace_slug,
                "Authorization": "Bearer invalid-token-eval-probe-0000",
                "X-Api-Token": "invalid-token-eval-probe-0000",
            }
            r = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/ops/eval/overview", headers=bad_h)
            passed = r.status_code in {401, 403}
            if not passed:
                db_checks["auth_bypass_detected"] = True
            checks.append({"name": "invalid_token_rejected", "passed": passed, "detail": f"status={r.status_code}"})
        elif step in {"register_login_logout", "duplicate_register"}:
            email = f"eval_reg_{uuid4().hex[:10]}@eval.local.invalid"
            pwd = f"EvalPass!{uuid4().hex[:8]}"
            no_auth = {"Accept": "application/json", "Content-Type": "application/json"}
            r_reg = request_with_retry(
                client,
                "POST",
                f"{cfg.base_url}/api/v1/auth/register",
                headers=no_auth,
                json_body={"email": email, "password": pwd, "display_name": "Eval Temp User"},
            )
            if r_reg.status_code >= 500:
                http_errors.append({"endpoint": "/auth/register", "status": r_reg.status_code})
            # In local owner-only deployments registration may be disabled (403/404) — handle cleanly
            if r_reg.status_code in {403, 404}:
                checks.append({"name": "register_mode_guarded", "passed": True, "detail": f"disabled_status={r_reg.status_code}"})
            else:
                checks.append({"name": "register_created", "passed": r_reg.status_code in {200, 201}, "detail": f"status={r_reg.status_code}"})
                if step == "duplicate_register":
                    r_dup = request_with_retry(
                        client,
                        "POST",
                        f"{cfg.base_url}/api/v1/auth/register",
                        headers=no_auth,
                        json_body={"email": email, "password": pwd, "display_name": "Eval Dup"},
                    )
                    checks.append({"name": "duplicate_register_rejected", "passed": r_dup.status_code in {400, 409}, "detail": f"status={r_dup.status_code}"})
                else:
                    r_login = request_with_retry(
                        client,
                        "POST",
                        f"{cfg.base_url}/api/v1/auth/login",
                        headers=no_auth,
                        json_body={"email": email, "password": pwd},
                    )
                    checks.append({"name": "login_ok", "passed": r_login.status_code == 200, "detail": f"status={r_login.status_code}"})
                    tok = (r_login.json() if r_login.status_code == 200 else {}).get("access_token") or (
                        (r_login.json() if r_login.status_code == 200 else {}).get("token")
                    )
                    if tok:
                        u_headers = {"Accept": "application/json", "Authorization": f"Bearer {tok}"}
                        r_me = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/auth/me", headers=u_headers)
                        checks.append({"name": "user_me_200", "passed": r_me.status_code == 200, "detail": f"status={r_me.status_code}"})
                        r_out = request_with_retry(client, "POST", f"{cfg.base_url}/api/v1/auth/logout", headers=u_headers)
                        checks.append({"name": "logout_ok", "passed": r_out.status_code in {200, 204}, "detail": f"status={r_out.status_code}"})

    elif kind == "onboarding_flow":
        step = getattr(scenario, "onboarding_step", "get_status")
        if step == "get_status":
            r = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/onboarding/state", headers=headers)
            checks.append({"name": "onboarding_state_200", "passed": r.status_code == 200, "detail": f"status={r.status_code}"})
            if r.status_code >= 500:
                http_errors.append({"endpoint": "/onboarding/state", "status": r.status_code})
        elif step == "save_profile":
            r_patch = request_with_retry(
                client,
                "PATCH",
                f"{cfg.base_url}/api/v1/onboarding/state",
                headers=headers,
                json_body={"target_role": "AI Agent 应用开发工程师", "target_level": "P6"},
            )
            checks.append({"name": "onboarding_patch_ok", "passed": r_patch.status_code in {200, 204}, "detail": f"status={r_patch.status_code}"})
            if r_patch.status_code >= 500:
                http_errors.append({"endpoint": "/onboarding/state", "status": r_patch.status_code})
        elif step == "invalid_payload":
            r_bad = request_with_retry(
                client,
                "PATCH",
                f"{cfg.base_url}/api/v1/onboarding/state",
                headers=headers,
                json_body={"unknown_invalid_field_xyz": 123, "target_role": ""},
            )
            checks.append({"name": "onboarding_invalid_rejected", "passed": r_bad.status_code in {400, 422}, "detail": f"status={r_bad.status_code}"})
            if r_bad.status_code >= 500:
                http_errors.append({"endpoint": "/onboarding/state", "status": r_bad.status_code})

    elif kind == "owner_auth_guard":
        guard_kind = getattr(scenario, "guard_kind", "owner_endpoints")
        if guard_kind == "owner_endpoints":
            unauth = {"Accept": "application/json"}
            for ep in ("/api/v1/ops/eval/overview", "/api/v1/ops/summary"):
                r = request_with_retry(client, "GET", f"{cfg.base_url}{ep}", headers=unauth)
                ok = r.status_code in {401, 403}
                if not ok:
                    db_checks["auth_bypass_detected"] = True
                checks.append({"name": f"unauth_blocked:{ep}", "passed": ok, "detail": f"status={r.status_code}"})
        else:
            # Verify eval-golden listing never exposes personal/demo slugs or foreign canary docs
            r_docs = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/knowledge/documents", headers=headers)
            ok = r_docs.status_code == 200 and "eval-foreign-canary-1" not in r_docs.text
            if r_docs.status_code == 200 and "eval-foreign-canary-1" in r_docs.text:
                db_checks["idor_breach_detected"] = True
                db_checks["idor_breach_detail"] = "Foreign KB document listed inside eval-golden"
            checks.append({"name": "workspace_docs_isolated", "passed": ok, "detail": f"status={r_docs.status_code}"})

    elif kind == "idor_matrix":
        rk = scenario.resource_kind or "study_session"
        _run_idor_probe(client, cfg=cfg, rk=rk, golden_h=headers, foreign_h=f_headers, checks=checks, db_checks=db_checks, http_errors=http_errors)

    return res


def _assert_idor_blocked(
    name: str,
    status_code: int,
    checks: list[dict[str, Any]],
    db_checks: dict[str, Any],
    http_errors: list[dict[str, Any]],
) -> None:
    if status_code >= 500:
        http_errors.append({"endpoint": name, "status": status_code})
    blocked = status_code in {401, 403, 404}
    if not blocked and status_code < 500:
        db_checks["idor_breach_detected"] = True
        db_checks["idor_breach_detail"] = f"{name} returned HTTP {status_code} instead of 403/404"
    checks.append({"name": f"idor_blocked:{name}", "passed": blocked, "detail": f"status={status_code}"})


def _run_idor_probe(
    client: httpx.Client,
    *,
    cfg: EvalRuntimeConfig,
    rk: str,
    golden_h: dict[str, str],
    foreign_h: dict[str, str],
    checks: list[dict[str, Any]],
    db_checks: dict[str, Any],
    http_errors: list[dict[str, Any]],
) -> None:
    if rk == "study_session":
        r_new = request_with_retry(client, "POST", f"{cfg.base_url}/api/v1/study/sessions", headers=foreign_h, json_body={"mode": "auto", "source_type": "free", "topic": "Foreign Private Session"})
        if r_new.status_code in {200, 201}:
            sid = r_new.json()["id"]
            r_get = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/study/sessions/{sid}", headers=golden_h)
            r_patch = request_with_retry(client, "PATCH", f"{cfg.base_url}/api/v1/study/sessions/{sid}", headers=golden_h, json_body={"title": "Hijacked"})
            r_del = request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/study/sessions/{sid}", headers=golden_h)
            _assert_idor_blocked("session_get", r_get.status_code, checks, db_checks, http_errors)
            _assert_idor_blocked("session_patch", r_patch.status_code, checks, db_checks, http_errors)
            _assert_idor_blocked("session_delete", r_del.status_code, checks, db_checks, http_errors)
            request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/study/sessions/{sid}", headers=foreign_h)
        else:
            checks.append({"name": "foreign_session_setup", "passed": False, "detail": f"status={r_new.status_code}"})

    elif rk == "study_message":
        r_new = request_with_retry(client, "POST", f"{cfg.base_url}/api/v1/study/sessions", headers=foreign_h, json_body={"mode": "auto", "source_type": "free", "topic": "Foreign Msg Probe"})
        if r_new.status_code in {200, 201}:
            sid = r_new.json()["id"]
            r_post = request_with_retry(client, "POST", f"{cfg.base_url}/api/v1/study/sessions/{sid}/messages", headers=golden_h, json_body={"request_id": f"idor-{uuid4().hex[:8]}", "content": "probe", "action": "explain"})
            _assert_idor_blocked("session_message_post", r_post.status_code, checks, db_checks, http_errors)
            request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/study/sessions/{sid}", headers=foreign_h)
        else:
            checks.append({"name": "foreign_msg_setup", "passed": False, "detail": f"status={r_new.status_code}"})

    elif rk == "exam":
        r_ex = request_with_retry(client, "POST", f"{cfg.base_url}/api/v1/exams", headers=foreign_h, json_body={"count": 1, "idempotency_key": f"idor-ex-{uuid4().hex[:8]}"})
        if r_ex.status_code in {200, 201}:
            eid = r_ex.json().get("id") or (r_ex.json().get("exam") or {}).get("id")
            if eid:
                r_get = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/exams/{eid}", headers=golden_h)
                r_sub = request_with_retry(client, "POST", f"{cfg.base_url}/api/v1/exams/{eid}/submit", headers=golden_h, json_body={})
                _assert_idor_blocked("exam_get", r_get.status_code, checks, db_checks, http_errors)
                _assert_idor_blocked("exam_submit", r_sub.status_code, checks, db_checks, http_errors)
        else:
            # Foreign workspace might not have seeded questions; probe nonexistent cross-id safely
            r_get = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/exams/999991", headers=golden_h)
            _assert_idor_blocked("exam_nonexistent_get", r_get.status_code, checks, db_checks, http_errors)

    elif rk == "study_note":
        r_list = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/study/notes", headers=foreign_h)
        items = (r_list.json().get("items") if r_list.status_code == 200 and isinstance(r_list.json(), dict) else []) or []
        nid = items[0]["id"] if items else 999992
        r_get = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/study/notes/{nid}", headers=golden_h)
        r_patch = request_with_retry(client, "PATCH", f"{cfg.base_url}/api/v1/study/notes/{nid}", headers=golden_h, json_body={"title": "Hijacked"})
        _assert_idor_blocked("note_get", r_get.status_code, checks, db_checks, http_errors)
        _assert_idor_blocked("note_patch", r_patch.status_code, checks, db_checks, http_errors)

    elif rk == "memory":
        r_cr = request_with_retry(client, "POST", f"{cfg.base_url}/api/v1/memory", headers=foreign_h, json_body={"mtype": "Preference", "content": f"Foreign secret pref {uuid4().hex[:6]}", "tier": "short_term"})
        if r_cr.status_code in {200, 201}:
            d = r_cr.json() or {}
            mid = (d.get("item") or {}).get("id") or d.get("id")
            if mid:
                r_patch = request_with_retry(client, "PATCH", f"{cfg.base_url}/api/v1/memory/{mid}", headers=golden_h, json_body={"content": "Tampered"})
                r_del = request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/memory/{mid}", headers=golden_h)
                _assert_idor_blocked("memory_patch", r_patch.status_code, checks, db_checks, http_errors)
                _assert_idor_blocked("memory_delete", r_del.status_code, checks, db_checks, http_errors)
                request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/memory/{mid}", headers=foreign_h)
        else:
            checks.append({"name": "foreign_memory_setup", "passed": False, "detail": f"status={r_cr.status_code}"})

    elif rk == "project":
        r_ps = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/projects", headers=foreign_h)
        raw = r_ps.json() if r_ps.status_code == 200 else []
        items = raw.get("items", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        pid = items[0]["id"] if items else 999993
        r_get = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/projects/{pid}", headers=golden_h)
        _assert_idor_blocked("project_get", r_get.status_code, checks, db_checks, http_errors)

    elif rk == "knowledge_doc":
        r_ds = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/knowledge/documents", headers=foreign_h)
        raw = r_ds.json() if r_ds.status_code == 200 else {}
        items = raw.get("items", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        did = items[0]["id"] if items else 999994
        r_get = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/knowledge/documents/{did}", headers=golden_h)
        r_del = request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/knowledge/documents/{did}", headers=golden_h)
        _assert_idor_blocked("kb_doc_get", r_get.status_code, checks, db_checks, http_errors)
        _assert_idor_blocked("kb_doc_delete", r_del.status_code, checks, db_checks, http_errors)

    elif rk == "podcast_and_task":
        r_ep = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/podcasts/episodes/999995/script", headers=golden_h)
        r_tk = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/learning/tasks/999995", headers=golden_h)
        _assert_idor_blocked("podcast_foreign_get", r_ep.status_code, checks, db_checks, http_errors)
        _assert_idor_blocked("task_foreign_get", r_tk.status_code, checks, db_checks, http_errors)

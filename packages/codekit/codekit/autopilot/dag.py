"""Deterministic stage dependency graph planner (`plan_steps`)."""
from __future__ import annotations

import sys

from codekit.autopilot.i18n import report_message, saved_language
from codekit.autopilot.model_client import (
    _effective_manifest,
    _impact_input,
    _reusable_module,
    _reusable_plan,
    _reuse_allowed,
)
from codekit.autopilot.schemas import (
    MODEL_STAGES,
    SECTIONS,
    StageError,
    _chunk_sources,
    _claim_contract,
    _claims,
    _groups,
    _module_specs,
    _read_key,
    claim_registry,
    fingerprint,
)


def _pkg():
    return sys.modules[__package__]


def plan_steps(context: dict, artifacts: dict[str, dict]) -> list[dict]:
    """Deterministic discovered graph. All returned prerequisite keys are stable."""
    specs = []
    language = saved_language(context.get("generation_language"))
    claim_contract = _claim_contract(context, artifacts)
    _pkg().stage_splits.validate_splits(context, artifacts)
    split_by_parent = {plan["parent"]["step_key"]: plan for plan in context.get("source_splits") or []}

    def add(key, stage, requires=(), payload=None, module_key=None):
        item = {
            "key": key,
            "stage": stage,
            "requires": list(requires),
            "payload": payload or {},
            "uses_model": stage in MODEL_STAGES,
        }
        if stage == "plan_modules" and _reusable_plan(
            context, _effective_manifest(artifacts, language), (payload or {}).get("paths", [])
        ):
            item["uses_model"] = False
        if stage == "analyze_change_impact" and _impact_input(context, artifacts["manifest"]) is None:
            item["uses_model"] = False
        if module_key:
            item["module_key"] = module_key
        specs.append(item)
        return key

    add("resolve", "resolve")
    if "resolve" not in artifacts:
        return specs
    page_keys, cursor, index = [], None, 0
    while True:
        key = f"manifest-page:{index:06d}"
        add(key, "manifest_page", ["resolve", *page_keys[-1:]], {"cursor": cursor})
        page_keys.append(key)
        if key not in artifacts:
            return specs
        page = artifacts[key]
        if page.get("complete"):
            break
        cursor = page.get("next_cursor")
        if cursor is None:
            raise StageError("MANIFEST_INCOMPLETE", "清单未完成且没有恢复游标")
        index += 1
    add("manifest", "manifest", ["resolve", *page_keys], {"page_keys": page_keys})
    if "manifest" not in artifacts:
        return specs
    budget = int((context.get("budget") or {}).get("input_chars") or 40000)
    manifest = artifacts["manifest"]
    semantic_requires = ["manifest"]
    if manifest["diff"].get("changes") and _reuse_allowed(context, manifest):
        add("impact", "analyze_change_impact", ["manifest"])
        if "impact" not in artifacts:
            return specs
        semantic_requires.append("impact")
    manifest = _effective_manifest(artifacts, language)
    partitions = _pkg()._manifest_partitions(manifest, budget)
    plan_keys = []
    for part in partitions:
        key = "plan:" + fingerprint([e["path"] for e in part])[:24]
        plan_keys.append(add(key, "plan_modules", semantic_requires, {"paths": [e["path"] for e in part]}))
    if not all(key in artifacts for key in plan_keys):
        return specs
    module_keys = []
    for plan_key, module in _module_specs({key: artifacts[key] for key in plan_keys}):
        module_key, paths = module["key"], module["paths"]
        result_key = "module:" + module_key
        module_keys.append(result_key)
        reusable = _reusable_module(context, manifest, module)
        if reusable:
            add(result_key, "reuse_module", ["manifest", plan_key], {"module": module}, module_key)
            continue
        read_keys = [_read_key(path) for path in paths]
        for path, read_key in zip(paths, read_keys):
            if not any(s["key"] == read_key for s in specs):
                add(read_key, "read_source", ["manifest"], {"path": path})
        if not all(k in artifacts for k in read_keys):
            continue
        chunks = _chunk_sources([artifacts[k] for k in read_keys])
        batches = _groups(chunks, max(1000, budget // 2))
        analysis_keys, read_paths = [], set(paths)
        all_batches_done = True
        available_paths = {e["path"] for e in manifest["entries"] if e.get("included")}
        max_rounds = int(
            (context.get("budget") or {}).get("module_read_rounds") or (1 + len(available_paths - read_paths))
        )
        for round_index in range(max_rounds):
            for chunk_index, batch in enumerate(batches):
                key = f"analyze:{module_key}:{round_index}:{chunk_index}"
                requires = [plan_key, "manifest", *sorted({_read_key(c["path"]) for c in batch})]
                payload = {
                    "module": module,
                    "sources": [{k: c[k] for k in ("source_id", "start_line", "end_line", "path")} for c in batch],
                    "analysis_key": key,
                }
                if key in split_by_parent:
                    plan = split_by_parent[key]
                    _pkg().stage_splits.validate_parent_spec(
                        plan, {"key": key, "payload": payload, "requires": requires, "module_key": module_key}
                    )
                    children = _pkg().stage_splits.plan_specs(plan)
                    specs.extend(children)
                    analysis_keys.append(children[-1]["key"])
                else:
                    analysis_keys.append(add(key, "analyze_module", requires, payload, module_key))
            if not all(k in artifacts for k in analysis_keys):
                all_batches_done = False
                break
            requested = sorted({r["path"] for k in analysis_keys for r in artifacts[k].get("read_requests", [])} - read_paths)
            if not requested:
                break
            if round_index == max_rounds - 1:
                raise StageError("BUDGET_EXHAUSTED", "模块仍需补读来源，本轮阅读预算已用完；成功模块和进度已保存")
            for path in requested:
                key = _read_key(path)
                if not any(s["key"] == key for s in specs):
                    add(key, "read_source", ["manifest"], {"path": path})
            if not all(_read_key(p) in artifacts for p in requested):
                all_batches_done = False
                break
            batches = _groups(_chunk_sources([artifacts[_read_key(p)] for p in requested]), max(1000, budget // 2))
            read_paths.update(requested)
        if all_batches_done:
            add(
                result_key,
                "module",
                [plan_key, "manifest", *analysis_keys],
                {"module": module, "analysis_keys": analysis_keys, "read_paths": sorted(read_paths)},
                module_key,
            )
    if not module_keys or not all(key in artifacts for key in module_keys):
        if not module_keys:
            add("report", "report", ["manifest"], {"module_keys": [], "section_keys": [], "cross_keys": []})
        return specs
    claims = _claims(artifacts, module_keys)
    if claim_contract == "legacy":
        claim_batches = _groups(claims, max(1000, budget // 2))
    else:
        try:
            claim_batches = claim_registry.group_claims(claims, max(1000, budget // 2))
        except ValueError:
            raise StageError("INPUT_TOO_LARGE", "无损结论及来源注册表超过阶段材料预算；未截断") from None

    def claim_payload(batch):
        result = {"claim_ids": [c["id"] for c in batch]}
        if claim_contract != "legacy":
            result.update(
                input_contract_version=claim_contract,
                claim_input_fingerprint=fingerprint(claim_registry.encode_claims(batch)),
            )
        return result

    version_key = "" if claim_contract == "legacy" else claim_contract + ":"
    cross_keys = []
    for i, batch in enumerate(claim_batches):
        cross_keys.append(
            add(f"cross:{version_key}{i}", "cross_module", module_keys, {**claim_payload(batch), "module_keys": module_keys})
        )
    if not all(key in artifacts for key in cross_keys):
        return specs
    section_keys = []
    for section in SECTIONS:
        title = report_message(f"section.{section}", language)
        for i, batch in enumerate(claim_batches):
            key = f"section:{version_key}{section}:{i}"
            section_keys.append(
                add(
                    key,
                    "explain_section",
                    [*module_keys, *cross_keys],
                    {
                        "section": section,
                        "title": title,
                        **claim_payload(batch),
                        "module_keys": module_keys,
                        "cross_keys": cross_keys,
                    },
                )
            )
    add(
        "report",
        "report",
        ["manifest", *module_keys, *cross_keys, *section_keys],
        {"module_keys": module_keys, "section_keys": section_keys, "cross_keys": cross_keys},
    )
    if artifacts.get("report", {}).get("coverage_status") == "COMPLETE":
        candidate_keys = []
        for i, batch in enumerate(claim_batches):
            candidate_keys.append(
                add(f"candidate-part:{version_key}{i}", "extract_candidates", ["report"], claim_payload(batch))
            )
        add("candidates", "candidates", candidate_keys, {"candidate_keys": candidate_keys})
    return specs

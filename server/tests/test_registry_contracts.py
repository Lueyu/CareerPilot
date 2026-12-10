"""Tests for Task A3: Harness contracts, fail-closed registries, skills indexing, visuals, code bridge, and entrypoints hook."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from app.ai.harness.contracts import (
    CapabilityPlugin,
    CodeSourceBridge,
    OpSpec,
    PackContract,
    PolicyPrincipal,
    ResourceKind,
    RuntimeCapabilities,
    SettingSpec,
    SkillIndexEntry,
    VisualKindSpec,
    WorkflowSpec,
)
from app.ai.harness.registry import (
    HarnessRegistry,
    ResourceRegistry,
    SettingsRegistry,
    SkillIndexRegistry,
    VisualRegistry,
    WorkflowRegistry,
)
from app.entrypoints import capability_plugins


class _StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = "ok"


class _ItemModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    title: str


async def _dummy_getter(_session: Any, _ctx: Any) -> str:
    return "dark"


async def _dummy_setter(_session: Any, _ctx: Any, value: Any) -> dict[str, Any]:
    return {"client_effects": [{"type": "set_theme", "value": value}]}


async def _dummy_list(_session: Any, _ctx: Any, **_kwargs: Any) -> list[dict[str, Any]]:
    return []


async def _dummy_get(_session: Any, _ctx: Any, _item_id: Any) -> dict[str, Any] | None:
    return None


async def _dummy_op(_session: Any, _ctx: Any, _args: Any) -> dict[str, Any]:
    return {"ok": True}


async def _dummy_undo(_session: Any, _ctx: Any, _before: dict[str, Any]) -> None:
    return None


def _dummy_visual_validator(
    _kind: str, raw: dict[str, Any], _sources: list[dict[str, Any]], _position: int
) -> tuple[dict[str, Any] | None, str | None]:
    return {"type": "table", "title": raw.get("title", "t")}, None


class _FakeCodeBridge:
    async def list_tree(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"entries": []}

    async def read_skeletons(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"skeletons": []}

    async def read_slices(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"slices": []}

    async def search_text(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"matches": []}


def test_valid_plugin_registration_and_json_describe(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "drill.md").write_text(
        "---\nname: drill\ntitle: 弱项专项突破\ndescription: 1 句核心直觉 + 踩坑对比 + 边界微测\ncommand: /drill\ntags: [practice, targeted]\n---\n\n# Drill\nFull directive body.\n",
        encoding="utf-8",
    )
    (skills_dir / "exam.md").write_text(
        "# /exam AI 实时出卷\n\n基于薄弱点生成闭卷蓝图。\n",
        encoding="utf-8",
    )

    bridge = _FakeCodeBridge()
    assert isinstance(bridge, CodeSourceBridge)

    plugin = CapabilityPlugin(
        id="study",
        description="Study session settings, notes, exam workflow, and visual teaching.",
        settings=(
            SettingSpec(
                path="ui.theme",
                scope="workspace",
                value_model=str,
                description="界面主题（深色/浅色/跟随系统）。",
                risk="T1",
                getter=_dummy_getter,
                setter=_dummy_setter,
                client_effect="set_theme",
                synonyms=("暗黑模式", "夜间模式", "dark mode"),
            ),
            SettingSpec(
                path="competency.estimated_level",
                scope="workspace",
                value_model=float,
                description="已评测能力掌握度（只读证据）。",
                risk="T0",
                getter=_dummy_getter,
                setter=None,
                readonly=True,
            ),
            SettingSpec(
                path="github.pat_secret",
                scope="workspace",
                value_model=str,
                description="GitHub PAT 凭据（仅安全表单写入）。",
                risk="T1",
                getter=_dummy_getter,
                setter=None,
                secret=True,
                secret_field="github_pat",
            ),
        ),
        resources=(
            ResourceKind(
                kind="note",
                description="学习笔记",
                item_model=_ItemModel,
                list_handler=_dummy_list,
                get_handler=_dummy_get,
                ops={
                    "create": OpSpec(
                        name="create",
                        args_model=_StrictArgs,
                        risk="T2",
                        handler=_dummy_op,
                        undo=_dummy_undo,
                    ),
                    "purge": OpSpec(
                        name="purge",
                        args_model=_StrictArgs,
                        risk="T3",
                        handler=_dummy_op,
                        confirm_phrase=lambda p: f"DELETE {p.get('value', 'ALL')}",
                    ),
                },
            ),
        ),
        workflows=(
            WorkflowSpec(
                name="exam",
                description="闭卷诊断考试",
                actions={
                    "start": OpSpec(
                        name="start",
                        args_model=_StrictArgs,
                        risk="T1",
                        handler=_dummy_op,
                    )
                },
            ),
        ),
        skills_dir=skills_dir,
        visuals=(
            VisualKindSpec(
                kind="table",
                description="结构化对比表",
                args_model=_StrictArgs,
                validator=_dummy_visual_validator,
                aliases=("comparison_table",),
            ),
        ),
        code_bridge=bridge,
    )

    reg = HarnessRegistry()
    reg.register_plugin(plugin)

    assert reg.settings.get("ui.theme") is not None
    assert reg.resources.get_op("note", "create") is not None
    assert reg.workflows.get_action("exam", "start") is not None
    assert reg.visuals.resolve("comparison_table") is not None
    assert reg.get_code_bridge() is bridge

    drill = reg.skills.get("drill")
    exam = reg.skills.get("exam")
    assert isinstance(drill, SkillIndexEntry)
    assert drill.title == "弱项专项突破"
    assert drill.command == "/drill"
    assert drill.tags == ("practice", "targeted")
    assert "Full directive body." in (reg.skills.read_content("drill") or "")
    assert exam is not None and exam.title == "/exam AI 实时出卷"
    assert "闭卷蓝图" in exam.description

    summary = reg.describe()
    encoded = json.dumps(summary, ensure_ascii=False)
    decoded = json.loads(encoded)
    assert len(decoded["settings"]) == 3
    assert len(decoded["resources"]) == 1
    assert len(decoded["workflows"]) == 1
    assert len(decoded["skills"]) == 2
    assert len(decoded["visuals"]) == 1
    assert decoded["has_code_bridge"] is True


def test_fail_closed_registry_validations_reject_invalid_contracts(tmp_path: Path) -> None:
    sreg = SettingsRegistry()
    valid_setting = SettingSpec(
        path="ui.theme",
        scope="workspace",
        value_model=str,
        description="Theme",
        risk="T1",
        getter=_dummy_getter,
        setter=_dummy_setter,
    )
    sreg.register(valid_setting)

    with pytest.raises(ValueError, match="Duplicate setting path"):
        sreg.register(valid_setting)

    with pytest.raises(ValueError, match="Readonly setting"):
        sreg.register(
            SettingSpec(
                path="competency.level",
                scope="workspace",
                value_model=float,
                description="RO",
                risk="T0",
                getter=_dummy_getter,
                setter=_dummy_setter,
                readonly=True,
            )
        )

    with pytest.raises(ValueError, match="requires a setter"):
        sreg.register(
            SettingSpec(
                path="ui.locale",
                scope="workspace",
                value_model=str,
                description="Missing setter",
                risk="T1",
                getter=_dummy_getter,
                setter=None,
                readonly=False,
                secret=False,
            )
        )

    with pytest.raises(ValueError, match="Secret setting"):
        sreg.register(
            SettingSpec(
                path="llm.api_key",
                scope="workspace",
                value_model=str,
                description="Secret with setter",
                risk="T1",
                getter=_dummy_getter,
                setter=_dummy_setter,
                secret=True,
            )
        )

    rreg = ResourceRegistry()
    valid_res = ResourceKind(
        kind="note",
        description="Note",
        item_model=_ItemModel,
        list_handler=_dummy_list,
        get_handler=_dummy_get,
        ops={"create": OpSpec(name="create", args_model=_StrictArgs, risk="T1", handler=_dummy_op)},
    )
    rreg.register(valid_res)

    with pytest.raises(ValueError, match="Duplicate resource kind"):
        rreg.register(valid_res)

    with pytest.raises(ValueError, match="confirm_phrase"):
        rreg.register(
            ResourceKind(
                kind="workspace",
                description="WS",
                item_model=_ItemModel,
                list_handler=_dummy_list,
                get_handler=_dummy_get,
                ops={"delete": OpSpec(name="delete", args_model=_StrictArgs, risk="T3", handler=_dummy_op)},
            )
        )

    with pytest.raises(ValueError, match="Readonly resource"):
        rreg.register(
            ResourceKind(
                kind="exam",
                description="Exam",
                item_model=_ItemModel,
                list_handler=_dummy_list,
                get_handler=_dummy_get,
                readonly=True,
                ops={"create": OpSpec(name="create", args_model=_StrictArgs, risk="T1", handler=_dummy_op)},
            )
        )

    wreg = WorkflowRegistry()
    valid_wf = WorkflowSpec(
        name="mock",
        description="Mock",
        actions={"start": OpSpec(name="start", args_model=_StrictArgs, risk="T1", handler=_dummy_op)},
    )
    wreg.register(valid_wf)
    with pytest.raises(ValueError, match="Duplicate workflow"):
        wreg.register(valid_wf)

    with pytest.raises(ValueError, match="confirm_phrase"):
        wreg.register(
            WorkflowSpec(
                name="danger_wf",
                description="Bad T3",
                actions={"wipe": OpSpec(name="wipe", args_model=_StrictArgs, risk="T3", handler=_dummy_op)},
            )
        )

    vreg = VisualRegistry()
    vreg.register(
        VisualKindSpec(
            kind="diagram",
            description="Diagram",
            args_model=_StrictArgs,
            validator=_dummy_visual_validator,
        )
    )
    with pytest.raises(ValueError, match="Duplicate visual"):
        vreg.register(
            VisualKindSpec(
                kind="diagram",
                description="Diagram 2",
                args_model=_StrictArgs,
                validator=_dummy_visual_validator,
            )
        )

    skreg = SkillIndexRegistry()
    with pytest.raises(ValueError, match="does not exist"):
        skreg.register_dir(tmp_path / "nonexistent", plugin_id="x")

    # Bad plugin registration rolls back atomically
    hreg = HarnessRegistry()
    bad_plugin = CapabilityPlugin(
        id="bad_atomic",
        settings=(
            SettingSpec(
                path="atomic.good",
                scope="workspace",
                value_model=str,
                description="Good",
                risk="T1",
                getter=_dummy_getter,
                setter=_dummy_setter,
            ),
            SettingSpec(
                path="atomic.bad",
                scope="workspace",
                value_model=str,
                description="Bad",
                risk="T1",
                getter=_dummy_getter,
                setter=None,
            ),
        ),
    )
    with pytest.raises(ValueError):
        hreg.register_plugin(bad_plugin)
    assert hreg.settings.get("atomic.good") is None
    assert not hreg.has_plugin("bad_atomic")

    with pytest.raises(ValueError):
        hreg.register_code_bridge(object(), owner="bad")  # type: ignore[arg-type]


def test_principal_runtime_pack_and_entrypoints_bootstrap() -> None:
    with pytest.raises(ValueError):
        PolicyPrincipal(channel="telegram")  # type: ignore[arg-type]

    pack = PackContract(
        id="ai-engineering",
        capabilities=frozenset({"repo_scan", "grill"}),
        ui_capabilities={"sandbox": False},
    )
    assert pack.allows_capability("repo_scan") is True
    assert pack.allows_capability("sandbox") is False
    assert pack.allows_capability("unknown") is False

    rt = RuntimeCapabilities(paired_devices=("mbp",), device_capabilities=frozenset({"repo_scan"}))
    assert rt.session_write_mode == "normal"

    reg = capability_plugins.bootstrap_all_plugins(reset=True)
    assert isinstance(reg, HarnessRegistry)

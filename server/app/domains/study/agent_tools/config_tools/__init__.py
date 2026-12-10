"""Lightweight cognitive collaboration tools (`inspect_workspace_config`, `manage_learning_goals`) & HITL committers."""
from app.domains.study.agent_tools.config_tools.inspect_tool import INSPECT_WORKSPACE_CONFIG_SPEC
from app.domains.study.agent_tools.config_tools.learning_goals_tool import (
    MANAGE_LEARNING_GOALS_TOOL_SPEC,
    commit_create_learning_task,
    commit_learning_direction_update,
)

CONFIG_CONTROL_TOOL_SPECS = (
    INSPECT_WORKSPACE_CONFIG_SPEC,
    MANAGE_LEARNING_GOALS_TOOL_SPEC,
)

CONFIG_HITL_COMMITTERS = {
    "propose_update_learning_direction": commit_learning_direction_update,
    "propose_create_learning_task": commit_create_learning_task,
}

__all__ = [
    "CONFIG_CONTROL_TOOL_SPECS",
    "CONFIG_HITL_COMMITTERS",
    "INSPECT_WORKSPACE_CONFIG_SPEC",
    "MANAGE_LEARNING_GOALS_TOOL_SPEC",
]

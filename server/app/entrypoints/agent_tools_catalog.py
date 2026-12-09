"""默认业务域 Agent 工具与视觉教学工具注册装配器（供 `app.ai.harness.tools` 惰性加载）。"""
from __future__ import annotations

from app.ai.harness.tools.hitl import register_hitl_committer
from app.ai.harness.tools.registry import (
    register_agent_tool,
    register_read_only_tools,
    register_visual_tools_provider,
)
from app.domains.learning.autonomous_memory_tools import AUTONOMOUS_MEMORY_TOOL_SPECS
from app.domains.learning.hitl_proposals import (
    HITL_PROPOSAL_TOOL_SPECS,
    _commit_memory_proposal,
    commit_practice_question_wrapper,
)
from app.domains.study.agent_tools import (
    PROJECT_IMPORT_TOOL_SPECS,
    READ_ONLY_TOOL_SPECS as DEFAULT_READ_ONLY_SPECS,
    V5_ACTION_TOOL_SPECS,
    V5_READ_ONLY_TOOL_SPECS,
    WEB_SEARCH_TOOL_SPECS,
    _commit_study_note_proposal,
)
from app.domains.study.agent_tools.config_tools import (
    CONFIG_CONTROL_TOOL_SPECS,
    CONFIG_HITL_COMMITTERS,
)
from app.domains.study.agent_tools.folder_tools import FOLDER_READ_TOOL_SPECS
from app.domains.study.agent_tools.import_tools import IMPORT_STAGING_TOOL_SPECS
from app.domains.study.teaching_tools import MAX_VISUAL_BLOCKS, TEACHING_VISUAL_TOOLS, validate_visual_tool_call


def register_default_agent_tools() -> None:
    register_read_only_tools((*DEFAULT_READ_ONLY_SPECS, *V5_READ_ONLY_TOOL_SPECS))
    register_visual_tools_provider(
        TEACHING_VISUAL_TOOLS,
        validate_visual_tool_call,
        max_blocks=MAX_VISUAL_BLOCKS,
    )
    for spec in AUTONOMOUS_MEMORY_TOOL_SPECS:
        register_agent_tool(spec)
    for spec in IMPORT_STAGING_TOOL_SPECS:
        register_agent_tool(spec)
    for spec in FOLDER_READ_TOOL_SPECS:
        register_agent_tool(spec)
    for spec in V5_ACTION_TOOL_SPECS:
        register_agent_tool(spec)
    for spec in PROJECT_IMPORT_TOOL_SPECS:
        register_agent_tool(spec)
    for spec in WEB_SEARCH_TOOL_SPECS:
        register_agent_tool(spec)
    for spec in CONFIG_CONTROL_TOOL_SPECS:
        register_agent_tool(spec)
    for spec in HITL_PROPOSAL_TOOL_SPECS:
        register_agent_tool(spec)
    register_hitl_committer('propose_study_note', _commit_study_note_proposal)
    register_hitl_committer('propose_memory_candidate', _commit_memory_proposal)
    register_hitl_committer('propose_practice_question', commit_practice_question_wrapper)
    for tool_name, committer in CONFIG_HITL_COMMITTERS.items():
        register_hitl_committer(tool_name, committer)

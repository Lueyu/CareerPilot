"""Natural-language configuration control plane tools & HITL committers."""
from app.domains.study.agent_tools.config_tools.benchmark_tool import (
    MANAGE_BENCHMARK_TOOL_SPEC,
    commit_benchmark_domains_update,
    commit_benchmark_profile_update,
    commit_benchmark_targets_update,
    commit_create_learning_task,
)
from app.domains.study.agent_tools.config_tools.feedback_tool import SUBMIT_USER_FEEDBACK_TOOL_SPEC
from app.domains.study.agent_tools.config_tools.inspect_tool import INSPECT_WORKSPACE_CONFIG_SPEC
from app.domains.study.agent_tools.config_tools.library_tool import (
    MANAGE_LIBRARY_TOOL_SPEC,
    commit_create_podcast,
    commit_delete_knowledge_doc,
    commit_delete_podcast,
    commit_merge_questions,
    commit_update_question_meta,
    commit_update_study_note,
)
from app.domains.study.agent_tools.config_tools.models_tool import (
    CONFIGURE_MODELS_TOOL_SPEC,
    commit_delete_llm_provider,
    commit_llm_budget_update,
    commit_model_routing_update,
    commit_model_toggle,
    commit_reset_llm_config,
)
from app.domains.study.agent_tools.config_tools.projects_tool import (
    MANAGE_PROJECTS_TOOL_SPEC,
    commit_archive_project,
    commit_project_autopilot_settings,
    commit_project_deep_scan,
)
from app.domains.study.agent_tools.config_tools.workspace_tool import (
    CONFIGURE_WORKSPACE_TOOL_SPEC,
    commit_create_workspace,
    commit_rename_workspace,
)

CONFIG_CONTROL_TOOL_SPECS = (
    INSPECT_WORKSPACE_CONFIG_SPEC,
    CONFIGURE_MODELS_TOOL_SPEC,
    MANAGE_PROJECTS_TOOL_SPEC,
    SUBMIT_USER_FEEDBACK_TOOL_SPEC,
    MANAGE_LIBRARY_TOOL_SPEC,
    MANAGE_BENCHMARK_TOOL_SPEC,
    CONFIGURE_WORKSPACE_TOOL_SPEC,
)

CONFIG_HITL_COMMITTERS = {
    "propose_model_routing_update": commit_model_routing_update,
    "propose_model_toggle": commit_model_toggle,
    "propose_llm_budget_update": commit_llm_budget_update,
    "propose_delete_llm_provider": commit_delete_llm_provider,
    "propose_reset_llm_config": commit_reset_llm_config,
    "propose_project_deep_scan": commit_project_deep_scan,
    "propose_project_autopilot_settings": commit_project_autopilot_settings,
    "propose_archive_project": commit_archive_project,
    "propose_delete_knowledge_doc": commit_delete_knowledge_doc,
    "propose_update_question_meta": commit_update_question_meta,
    "propose_merge_questions": commit_merge_questions,
    "propose_update_study_note": commit_update_study_note,
    "propose_create_podcast": commit_create_podcast,
    "propose_delete_podcast": commit_delete_podcast,
    "propose_benchmark_profile_update": commit_benchmark_profile_update,
    "propose_benchmark_domains_update": commit_benchmark_domains_update,
    "propose_benchmark_targets_update": commit_benchmark_targets_update,
    "propose_create_learning_task": commit_create_learning_task,
    "propose_rename_workspace": commit_rename_workspace,
    "propose_create_workspace": commit_create_workspace,
}

__all__ = [
    "CONFIG_CONTROL_TOOL_SPECS",
    "CONFIG_HITL_COMMITTERS",
]

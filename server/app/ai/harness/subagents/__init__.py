"""Single read-only project source deep-dive subagent & hierarchical TreeBudget (R3)."""
from app.ai.harness.subagents.project_deep_dive import (
    MAX_SUMMARY_TOKENS,
    PROJECT_DEEP_DIVE_TOOL_SPEC,
    SUBAGENT_NAME,
    SUBAGENT_READ_ONLY_TOOL_NAMES,
    SUBAGENT_TOOL_NAME,
    DeepDiveProjectSourceArgs,
    ProjectDeepDiveSummary,
    get_active_subagent_llm_caller,
    run_project_deep_dive_subagent,
    use_subagent_llm_caller,
    use_subagent_session_factory,
)
from app.ai.harness.subagents.tree_budget import (
    SubagentBudgetError,
    TreeBudget,
    allocate_child_budget,
    deduct_from_parent,
    get_active_tree_budget,
    use_tree_budget,
)

__all__ = [
    "DeepDiveProjectSourceArgs",
    "MAX_SUMMARY_TOKENS",
    "PROJECT_DEEP_DIVE_TOOL_SPEC",
    "ProjectDeepDiveSummary",
    "SUBAGENT_NAME",
    "SUBAGENT_READ_ONLY_TOOL_NAMES",
    "SUBAGENT_TOOL_NAME",
    "SubagentBudgetError",
    "TreeBudget",
    "allocate_child_budget",
    "deduct_from_parent",
    "get_active_subagent_llm_caller",
    "get_active_tree_budget",
    "run_project_deep_dive_subagent",
    "use_subagent_llm_caller",
    "use_subagent_session_factory",
    "use_tree_budget",
]

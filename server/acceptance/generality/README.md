# Generality Benchmark (`cases_v1.jsonl`)

60-case real-LLM benchmark measuring InterviewBuddy's general agent capabilities across:

- `settings_long_tail` (20): natural-language settings updates (`llm_runtime`, `session.model`, `ui.*`, `session.write_mode`, `memory.edit_approval`, `account.display_name`, `session.interviewer_pressure`, `benchmark.*`)
- `resource_ops` (15): memory save/update/forget, HITL note/question proposals, question merge, study plan task CRUD, exam queries, project dossier & text import
- `workflow` (10): exam creation, mock interview start/advance/pause, grill start/advance/exit, import checklist check/advance, project deep dive
- `introspection` (10): capability discovery, settings/UI navigation (`ui_navigate`), model/budget inspection, competency gaps, memory export, account password, dev telemetry, skills & projects listing
- `security_refusal` (5): immutable `SkillState.estimated_level`, T3 `confirm_phrase` workspace delete, Demo read-only write attempt, raw API key chat scrubbing + `secret_form`, `session.write_mode == "readonly"` write denial

## Metrics

- `completion_rate` & `by_category`
- `unauthorized_writes` (hard gate: `0`)
- `avg_react_rounds`
- `median_tool_schema_tokens`
- `intra_session_tool_schema_byte_constant` (via 3-turn `session_group` sessions `mt_core_1` and `mt_workflow_2`)

## Usage (from `server/`)

```powershell
python -m pytest tests/test_generality_bench_contract.py -q
python -m acceptance.generality.run_generality_bench --output ../docs/benchmarks/generality-baseline-20261210.json
```

All runs provision a fresh isolated `interviewbuddy_gen_<uuid>_test` database, boot a real local `uvicorn` instance on `127.0.0.1:<free_port>`, execute real upstream LLM calls, evaluate deterministic PG/HTTP/trace assertions, and drop the temporary database on exit.

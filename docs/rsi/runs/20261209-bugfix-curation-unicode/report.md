# RSI 优化报告 · 20261209-bugfix-curation-unicode（bugfix · KEEP）

## 一、改了哪些东西
- **改动层级**：Tier 2（Bugfix Track · `tier2_bugfix`）
- **目标错误指纹**：`71c1684d68c45ca0`（`exam_generation / CURATION_FAILED`）
- **分支 / PR**：`rsi/20261209-bugfix-curation-unicode` → `dev`
- **改动文件与 Diff 要点**：
  - `server/app/domains/project/ephemeral_scanner.py`：新增 `_sanitize_pg_text`，在 `_decode_text_bytes` 及 `extract_text_from_upload_bytes`（覆盖 PDF/DOCX/ZIP/Markdown/Text 所有分支）出口剥离 NUL 字节（`\x00`）与孤立 UTF-16 代理项（`\ud800-\udfff`）。
  - `server/app/domains/bank/autonomous_curation.py`：新增 `_sanitize_pg_text` / `_sanitize_pg_json` 递归清洗，在写入 `BackgroundTask.config_json`、`CurationDecisionTrace`（`context_snapshot_json`、`raw_question_json`、`rationale`）与 `Question` 前统一净化不可入库字符；同时新增 `_safe_curation_error_message`，将 SQLAlchemy/asyncpg 内部异常保留在服务端日志中，不再向前端 `error_detail` 泄露原始 `[SQL: INSERT INTO ...]` 语句。
  - `server/tests/test_curation_unicode_sanitization.py`：新增 3 个基于真实 PostgreSQL 测试库的 Red→Green 回归测试，覆盖 NUL 字节附件提取、含 `\x00` 与孤立代理项 `\ud800` 的全流程收编入库、以及 SQL 异常脱敏边界。

## 二、具体优化思路是什么
- **触发问题与定位证据**：
  - 线上 ECS 诊断 `diag:exam_generation:68`（`task_136f62f2db2f45df`，标题「面经智能导入与筛选 · 3 个文件」）记录明确数据库崩溃：`(sqlalchemy.dialects.postgresql.asyncpg.Error) unsupported Unicode escape sequence [SQL: INSERT INTO curation_decision_traces ...]`。
  - 虽因近期发布导致 `triage-errors` 将其标为 `STALE_RELEASE`，但源码复核证实 `origin/dev` 仍完全未修复该问题。
- **根因拆解**：
  - PostgreSQL `JSONB` 与 `TEXT` 类型严格拒绝 `\u0000`（NUL 字节）及孤立 UTF-16 代理项。上传的 PDF/DOCX/文本中携带的 `\x00` 未经 `ephemeral_scanner.py`（`pypdf`/`fitz`/`python-docx`/`_decode_text_bytes`）和 `autonomous_curation.py` 清洗，直接进入 `INSERT INTO curation_decision_traces` 触发 `asyncpg.exceptions.UntranslatableCharacterError`，导致整个导入任务失败，且 `except Exception` 直接把 `str(exc)[:240]` 暴露到用户可见错误消息中。
- **方案取舍**：
  - 在「文档解析出口（`ephemeral_scanner.py`）」和「收编持久化入口（`autonomous_curation.py`）」双层剥离 `\x00` 与孤立代理项，确保附件解析、粘贴文本及大模型返回内容均不会击穿 PostgreSQL 编码限制，同时保持既有业务语义不变。

## 三、为什么觉得有效
1. **因果机理**：彻底清除所有会触发 PostgreSQL `unsupported Unicode escape sequence` 的非法码点（`\x00` 与 `\ud800-\udfff`），使 `BackgroundTask`、`CurationDecisionTrace` 与 `Question` 的 `JSONB`/`TEXT` 写入 100% 安全，同时消除错误路径的 SQL 信息泄露。
2. **确定性防伪 Bugfix 门禁实证（`careerpilot.rsi_bugfix_gate_result.v1`）**：
   - **Red（补丁前）**：在独立 PostgreSQL 测试库运行 `python -m pytest server/tests/test_curation_unicode_sanitization.py -q` 退出码 `1`（3/3 失败，逐字复现 `asyncpg.exceptions.UntranslatableCharacterError: unsupported Unicode escape sequence DETAIL: \u0000 cannot be converted to text.` 与 `[SQL: INSERT INTO ...]` 泄露）。
   - **Green（补丁后）**：同一复现测试 3/3 通过（exit `0`）。
   - **回归集**：`test_v5_scanner_curation_and_plan.py` + `test_curation_unicode_sanitization.py` 7/7 通过（exit `0`）。
   - **门禁裁决**：`verdict = "KEEP"`。
3. **预期线上收益与风控回滚条件**：
   - 上传任意含不可见控制字符或特殊编码的 PDF/DOCX/面经文件不再触发 `CURATION_FAILED` 入库崩溃。
   - 回滚方式：纯函数清洗逻辑、无 DB schema 变更，可通过 `git revert` 或 Watchdog 秒级回滚。

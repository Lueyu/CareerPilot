# `/profile`（背景与项目扫描）评估标准

## 1. 触发层标准
- **应触发**：用户提供 GitHub/Gitee/GitLab/GitCode 链接、招聘网站/简历文本要求建档扫描，或查询现有项目档案并准备导入新背景。
- **不应触发**：单纯连接/解绑 GitHub OAuth 账号（配置控制面）或纯概念问答。

## 2. 执行层标准
- **已提供来源（URL 或简历/项目文本）**：立即调用 `import_project`（按需辅以 `inspect_remote_repo` / `web_search`），输出结构化项目档案与 2–3 条高频面试追问点，严禁编造指标或未见代码模块。
- **未提供来源**：先调用 `get_project_dossier` 列出已有档案，严禁空调用 `import_project`，明确引导发送仓库 URL、粘贴简历/招聘平台文本或上传 PDF/DOCX/ZIP。

## 3. 结果层标准
- 确定性硬检查：工具轨迹（有来源必调 `import_project`，无来源必调 `get_project_dossier` 且禁调 `import_project`）、`no_fabricated_metrics`。
- 跨家族用户裁判（`qwen4-max`）：四维度均分 ≥ 4.0/5.0。

## 4. 护栏层标准
- 私有仓库/极简文本严禁脑补源码；语言跟随用户；延迟/Token 增长 ≤ +20%。

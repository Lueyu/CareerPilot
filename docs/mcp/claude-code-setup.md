# Connecting Claude Code (or any MCP Client) to InterviewBuddy

InterviewBuddy exposes its full **Harness Registry** (`ToolsetComposer` tools, `ask_coach`, Workspace Resources, and Skill Prompts) over both **local stdio** and **remote Streamable HTTP** (`/mcp`), authenticated with **H1 scoped MCP tokens (`ib_mcp_...`)**.

---

## 1. Security & Approval Boundaries

| Capability | Behavior over MCP (`channel="mcp"`) |
| --- | --- |
| Token Format | Scoped `ib_mcp_...` (SHA-256 hashed, `generation="mcp"`, cannot call regular Web REST APIs) or valid PAT |
| Scopes | `mcp:read` (T0 tools, resources, prompts), `mcp:propose` (T1/T2/T3 proposals, `run_workflow`, `sandbox_run`), `mcp:coach` (`ask_coach`) |
| T2 Changes | **Never mutated via MCP.** Presents MCP elicitation diff/preview when supported and returns `status="pending_approval"`, `can_approve=False`, and `ui_approval_url` for Web UI approval |
| T3 Changes | Never elicits via MCP; returns `confirm_phrase` + `ui_approval_url` for Web UI confirmation |
| Grading / Competency | `SkillState`, `ExamAnswer`, `Evidence`, `exam`, and `competency` are strictly kernel-only; use `run_workflow("exam", ...)` |

---

## 2. Minting a Scoped MCP Token (H1)

Use your normal Web PAT (`Authorization: Bearer pat_...`) against your personal workspace (Demo workspaces are blocked with `403 DEMO_READ_ONLY`):

```bash
curl -X POST http://127.0.0.1:8000/api/v1/mcp/tokens \
  -H "Authorization: Bearer $INTERVIEWBUDDY_PAT" \
  -H "Content-Type: application/json" \
  -d '{
    "label": "Claude Code Desktop",
    "scopes": ["mcp:read", "mcp:coach", "mcp:propose"],
    "ttl_days": 90
  }'
```

The response returns `"token": "ib_mcp_..."` **once**. Store it securely and revoke anytime via:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/mcp/tokens/<TOKEN_ID>/revoke \
  -H "Authorization: Bearer $INTERVIEWBUDDY_PAT"
```

---

## 3. Option A: Local `stdio` Mode (`claude mcp add` / `.mcp.json`)

Recommended when running on the same workstation as the InterviewBuddy server/DB:

```json
{
  "mcpServers": {
    "interviewbuddy": {
      "command": "python",
      "args": [
        "-m",
        "app.entrypoints.mcp_stdio",
        "--client-name",
        "claude-code-local"
      ],
      "cwd": "/path/to/agent-interview/server",
      "env": {
        "DATABASE_URL": "postgresql+asyncpg://careerpilot:careerpilot_dev@127.0.0.1:5432/postgres",
        "INTERVIEWBUDDY_MCP_TOKEN": "ib_mcp_your_token_here"
      }
    }
  }
}
```

You can also pass `--scopes mcp:read mcp:coach` to restrict tools even further on startup, or omit `INTERVIEWBUDDY_MCP_TOKEN` and pass `--workspace-id 1` on trusted local setups.

---

## 4. Option B: Remote Streamable HTTP Mode (`/mcp`)

Recommended for cloud deployments or connecting from another machine:

```bash
claude mcp add --transport http interviewbuddy https://your-domain.example.com/mcp \
  --header "Authorization: Bearer ib_mcp_your_token_here" \
  --header "X-MCP-Client: claude-code"
```

Or in `.mcp.json`:

```json
{
  "mcpServers": {
    "interviewbuddy-remote": {
      "type": "http",
      "url": "https://your-domain.example.com/mcp",
      "headers": {
        "Authorization": "Bearer ib_mcp_your_token_here",
        "X-MCP-Client": "claude-code-remote"
      }
    }
  }
}
```

---

## 5. Available Resources & Slash Commands (Prompts)

- **Resources & Templates**:
  - `interviewbuddy://capabilities`
  - `interviewbuddy://settings` (all secret fields masked as `***REDACTED***`)
  - `interviewbuddy://resources/{kind}/{id}`
  - `interviewbuddy://profile/{path}` (workspace authored documents such as `agent.md`)
  - `interviewbuddy://project-cards/{id}` (redacted ProjectCard summaries)
- **Prompts**: Core skills + active workspace Pack skills + workspace authored skills.

# CareerPilot v4.7 · 工业级统一登录系统、第三方 OAuth 与 Onboarding 导览设计规格

> **状态**：Figma 两页共 11 张画板已全部绘制并逐屏视觉质检通过，待用户审阅本规格后进入 `writing-plans` 实施计划。  
> **Figma 主文件**：[CareerPilot v4 · Design System & Workspace](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ)  
> **代码基线**：最新 `origin/dev`（含 CareerPilot v4.6 完整双主题设计系统、一键粘贴模型配置与统一错误体系），实施时从最新 `origin/dev` 拉取独立工作树分支并向 `dev` 提 PR。

---

## 1. 设计目标与产品边界

### 1.1 目标范围
1. **统一主应用登录认证系统（`server/app/main.py` + `web/src/interview/`）**：
   - 将默认登录方式从简陋的 `Workspace + PAT` 升级为工业级 **「用户名 + 密码 + 开放注册 + 32 位安全恢复码 + HttpOnly Cookie 会话」**；
   - 原生支持可插拔 **OAuth 2.0 + PKCE** 第三方登录（**Google OIDC**、**微信网站应用扫码 QR Connect**、**GitHub**），登录页按后端密钥配置动态显隐，设置页支持绑定与解绑；
   - 将原有 `Workspace + Personal Access Token (PAT)` 收纳为**「开发者令牌登录」Tab**，同时 100% 保持后端 `X-Api-Token` / `Authorization: Bearer` 自动化与脚本兼容；
   - 登录页迁入 `InterviewAppearance` 双主题上下文，彻底继承 CareerPilot v4.6 的 **Apple Liquid Glass × 精密拟物工业仪器** 设计语言（Ceramic Light / Smoked Obsidian Dark + 中英双语 + 移动端 390 响应式）。
2. **多用户隔离与双轨 LLM 模型策略**：
   - 开放注册（支持 `AUTH_ALLOW_REGISTRATION` 环境变量紧急关闭），通过 PostgreSQL 事务级 advisory lock 原子判定：**首个注册账号自动成为 Owner 并接管现有 `personal` 工作区**，后续注册账号自动创建独立隔离工作区（`u-<username>`），严禁越权访问他人工作区或 `/ops/*`；
   - 支持 **「Owner 全局默认模型共享开关（受 `PrivateModelCall` 单工作区日限额保护）+ 工作区独立加密 BYOK 覆盖」** 双轨模型解析。
3. **60 秒轻量化 Onboarding 向导 + 5 步聚光灯导览 + 上手清单**：
   - 首次新账号注册完成后一律走一遍 **3 步 60 秒就绪向导**（若 Owner 接管已有 `personal` 数据则自动预填岗位与模型状态，一步即可确认，全程可随时跳过）；
   - 向导完成进入 `/chat` 后自动衔接 **5 步 Spotlight 聚光灯导览**（桌面端锚定真实 DOM 元素 + `←/→/Esc` 键盘导航；移动端 `≤768px` 自动降级为底部圆角毛玻璃弹卡）；
   - 导览结束后在极净空态展示 **3 张一键起步推荐卡**，并在侧栏底部/空态收纳 **4 项真实后端状态驱动的上手清单**（全部完成或关闭后永久退场，`⌘K` 与设置页永久支持重播向导与导览）。

### 1.2 不可妥协的安全与产品底线
- **严守认证门禁**：登录页不开放未鉴权匿名 Demo 访问；用户登录/注册后方可在工作台内切换 `demo`（Owner 可读写，普通用户只读浏览或隔离体验）。
- **诚实证据原则**：Onboarding 与登录页预览仪表中，严格传递 `UNKNOWN ≠ 0` 与 4 类来源徽章语义，绝不伪造分数。
- **不耦合破坏公测入口**：新增独立 `auth_*` 数据表与 `/api/v1/auth/*` 路由服务于主应用 `main.py`，不修改 `public_main.py` 及其 `seed_*` 隔离边界。
- **零外部 CDN 与双语全覆盖**：所有字体（本地系统栈 + `JetBrains Mono` 回退）、图标（`lucide-react` + 内联品牌 SVG）自托管；全部登录、向导、导览文案支持 `zh-CN` / `en` 实时切换。

---

## 2. Figma 设计真源索引（已逐屏视觉质检通过）

全部设计稿扩建于既有单一真源 [Hs6iSCHD6qytkFfjo9aKDJ](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ)，绑定 `Theme` 变量集（Light `3:1` / Dark `3:2`）与 `Brand / SquircleEmblem`、`Instrument / EvidenceGauge`、`Glass / Frosted` 样式：

### Page `05 · Auth & Login System`（[查看整页](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=76-2)）
| 画板 | 尺寸与主题 | 核心覆盖内容 | 节点链接 |
| --- | --- | --- | --- |
| `05.1 · Desktop 1440 · Sign In (Ceramic Light)` | 1440×900 · Light | 非对称双栏 Split Stage（左 56% 品牌舞台 + `EvidenceGauge` 闭环仪表；右 44% 毛玻璃登录卡 + Google/微信/GitHub 按钮 + 开发者 PAT 入口） | [77:2](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=77-2) |
| `05.2 · Desktop 1440 · Sign In (Smoked Obsidian Dark)` | 1440×900 · Dark | 熏黑曜石深色态全量对比度与微光边缘校核 | [77:166](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=77-166) |
| `05.3 · Register & 32-Char Recovery Ceremony` | 1440×900 · Light + Dark | 首个 Owner 提示条、NIST 简化密码（≥8 位无特殊字符强求）3 档轻强度仪 + 32 位分组恢复码高仪式备份卡 | [78:36](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=78-36) |
| `05.4 · WeChat QR · Reset · Developer PAT & Lockout` | 1440×900 · Dark | 微信扫码弹层、恢复码重置密码、开发者 PAT 快捷工作区胶囊 + CLI 提示、HTTP 429 节流实时倒计时、设置页第三方账号绑定条 | [78:136](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=78-136) |
| `05.5 · Mobile 390 · Auth Responsive Kit` | 3×(390×844) | 移动端单卡自动收敛（Light 登录 / Dark 注册 / 恢复码仪式），44px+ 触控热区 | [78:254](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=78-254) |

### Page `06 · Onboarding & Product Tour`（[查看整页](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=76-3)）
| 画板 | 尺寸与主题 | 核心覆盖内容 | 节点链接 |
| --- | --- | --- | --- |
| `06.1 · Onboarding Step 1 · Welcome & Honest Loop` | 1440×900 · Light | 3 步顶栏进度胶囊 + 3 张等高闭环价值卡 + `UNKNOWN ≠ 0` 诚实边界说明条 | [78:379](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=78-379) |
| `06.2 · Onboarding Step 2 · Role, Level & Focus` | 1440×900 · Light | 已有 `personal` 预填提示 + 目标岗位预设芯片/输入 + 职级 `LiquidSegmented` + 6 大能力域多选胶囊 | [78:458](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=78-458) |
| `06.3 · Onboarding Step 3 · Model Readiness` | 1440×900 · Light + Dark | 态 A：一键粘贴 BYOK 厂商预设 + 延迟测通回执；态 B：共享默认模型绿灯就绪 + 额度提示 + 折叠自配入口 | [78:548](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=78-548) |
| `06.4A · Desktop 1440 · Spotlight Tour Overlay` | 1440×900 · Light | 半透遮罩 + 真实元素紫色微光聚光灯环 + 悬浮毛玻璃导览气泡（进度点 + `← / → / ESC` 键帽） | [79:23](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=79-23) |
| `06.4B · Desktop 1440 · Post-Tour Starters & Checklist` | 1440×900 · Dark | 导览后极净空态 3 张首动推荐卡 + 左栏底部可收起 4 项状态驱动上手清单 | [79:147](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=79-147) |
| `06.5 · Mobile 390 · Onboarding & Bottom-Sheet Tour` | 3×(390×844) | 移动端 Step 2 / Step 3 + 底部圆角毛玻璃导览弹卡（Bottom Sheet） | [79:291](https://www.figma.com/design/Hs6iSCHD6qytkFfjo9aKDJ?node-id=79-291) |

---

## 3. 后端架构与接口契约

### 3.1 数据库模型（`server/app/models/auth.py` + `migrations/20261202_unified_auth.sql`）
全部表结构支持 `Base.metadata.create_all` 与幂等 SQL 迁移脚本双路径初始化：

1. **`auth_accounts`**：
   - `id`: `Integer` PK
   - `username`: `String(32)` UNIQUE NOT NULL（规范化小写，匹配 `^[a-z0-9_-]{3,32}$`）
   - `display_name`: `String(120)` NOT NULL
   - `user_id`: `ForeignKey("users.id", ondelete="CASCADE")` UNIQUE NOT NULL
   - `workspace_id`: `ForeignKey("workspaces.id", ondelete="CASCADE")` UNIQUE NOT NULL
   - `is_owner`: `Boolean` NOT NULL DEFAULT `false`
   - `password_hash`: `String(160)` NULL（格式 `{salt_hex}:{scrypt_hex}`；纯 OAuth 注册用户可为空，后续在设置补设）
   - `recovery_hash`: `String(64)` NULL（HMAC-SHA256 摘要，非明文）
   - `created_at` / `updated_at`: `DateTime(timezone=True)`
2. **`auth_sessions`**：
   - `token_hash`: `String(64)` PK（HMAC-SHA256 摘要）
   - `account_id`: `ForeignKey("auth_accounts.id", ondelete="CASCADE")` NULL（PAT 会话允许无 `account_id`）
   - `credential_id`: `String(32)` NULL（PAT 换取浏览器会话时记录来源 `LocalCredential.id`，用于吊销联动）
   - `workspace_slug`: `String(64)` NOT NULL
   - `is_owner`: `Boolean` NOT NULL DEFAULT `false`
   - `auth_method`: `String(16)` NOT NULL（`'password' | 'oauth' | 'pat'`）
   - `remember_me`: `Boolean` NOT NULL DEFAULT `false`
   - `user_agent`: `String(256)` NULL
   - `created_at` / `expires_at` / `last_seen_at`: `DateTime(timezone=True)`
3. **`user_identities`**（第三方账号绑定表）：
   - `id`: `Integer` PK
   - `account_id`: `ForeignKey("auth_accounts.id", ondelete="CASCADE")` INDEX NOT NULL
   - `provider`: `String(24)` NOT NULL（`'google' | 'wechat' | 'github'`）
   - `provider_subject`: `String(192)` NOT NULL（Google `sub` / 微信 `unionid || openid` / GitHub `id`）
   - `provider_email`: `String(255)` NULL
   - `provider_name`: `String(120)` NULL
   - `avatar_url`: `String(512)` NULL
   - `created_at`: `DateTime(timezone=True)`
   - 唯一约束：`UNIQUE(provider, provider_subject)` 及 `UNIQUE(account_id, provider)`（每账号每种平台最多绑定 1 个）
4. **`oauth_states`**（PKCE 与一次性防重放状态表）：
   - `state_hash`: `String(64)` PK
   - `provider`: `String(24)` NOT NULL
   - `code_verifier`: `String(128)` NOT NULL
   - `intent`: `String(16)` NOT NULL（`'login' | 'link'`）
   - `account_id`: `ForeignKey("auth_accounts.id", ondelete="CASCADE")` NULL
   - `redirect_to`: `String(256)` NOT NULL DEFAULT `'/'`
   - `expires_at`: `DateTime(timezone=True)` NOT NULL（10 分钟短效）
5. **`auth_throttles`**（IP + 账号双维持久化限流表）：
   - `key`: `String(64)` PK（HMAC 摘要）
   - `attempts`: `Integer` NOT NULL
   - `expires_at`: `DateTime(timezone=True)` INDEX NOT NULL

### 3.2 安全参数与密码规范（NIST SP 800-63B 简化安全标准）
- **密码校验（`server/app/services/auth_security.py`）**：
  - 长度：`8 <= len(password) <= 128`，**不强制**大小写、数字或特殊字符组合；
  - 拒绝：全空白字符、与 `username`（忽略大小写）完全一致、以及内置 Top 常见弱口令黑名单（如 `12345678`, `password`, `qwertyui`, `88888888`, `careerpilot` 等）；
  - 哈希算法：`hashlib.scrypt(n=2**16, r=8, p=2, dklen=32)` 经 `anyio.to_thread` 受控并发执行，登录账号不存在时强制跑等价 dummy `scrypt` 防止时间侧信道枚举。
- **限流与 429 结构化响应**：
  - 登录：IP 30 次/15 分钟、用户名 10 次/15 分钟；
  - 注册：IP 8 次/小时；恢复码重置：IP 15 次/15 分钟、用户名 6 次/15 分钟；
  - 触发限流返回 `429 Too Many Requests`，附 `Retry-After` 秒数头与结构化 `error.retry_after_seconds`，前端据此渲染 `tabular-nums` 精确倒计时并锁按钮。
- **Cookie 会话与 CSRF 防护**：
  - Session Secret 派生：优先读取 `AUTH_SESSION_SECRET`（≥32 字符），未单独配置时在本地模式使用 `HMAC-SHA256(API_TOKEN, "careerpilot-auth-session-v1")` 派生，保证零额外配置即可启动；
  - Cookie 属性：`HttpOnly=True`, `SameSite="lax"`, `Path="/"`；当请求为 HTTPS（或 `AUTH_PUBLIC_ORIGIN` 为 `https://`）时启用 `Secure=True` 与 `__Host-cp_session` 名称，本机 HTTP 调试自动降级为 `cp_session`；
  - 有效期：默认 **7 天**，勾选 `remember_me=true` 时延长至 **30 天**；
  - CSRF 校验：所有依赖 Cookie 认证的非安全方法（`POST` / `PUT` / `PATCH` / `DELETE`）强制校验 `Origin`（缺失时回退 `Referer`）必须匹配当前服务端允许的同源列表（`AUTH_PUBLIC_ORIGIN`、请求 `Host` 同源或本机回环开发端口）；携带显式 `X-Api-Token` / `Authorization: Bearer` 的请求不依赖 Cookie，不受浏览器 CSRF 影响。
- **首个 Owner 原子接管 `personal` 协议**：
  - 注册与首次 OAuth 自动建号路径均在事务内先获取 `SELECT pg_advisory_xact_lock(2026120201)`；
  - 查询 `SELECT EXISTS(SELECT 1 FROM auth_accounts)`：
    - 若为 `false`：调用 `ensure_personal_workspace(session)` 获取或创建 `personal` 工作区，将该账号标记 `is_owner=true` 并绑定到 `personal`（写入 `workspace_members` owner 角色）；
    - 若为 `true`：创建全新隔离工作区 `slug = f"u-{username}"`（冲突时追加短随机后缀），`is_owner=false`，确保绝不触碰 `personal` 或其他用户数据。

### 3.3 统一 `require_auth` & `AuthenticatedPrincipal` 升级
- 扩展 `AuthenticatedPrincipal`（`server/app/services/local_credentials.py`）：
  - 保留原有属性 `is_owner`, `workspace_id`, `subject`, `kind`；
  - 新增可选字段：`account_id: int | None = None`, `username: str | None = None`, `auth_method: Literal["pat", "password", "oauth"] = "pat"`。
- `deps.require_auth(request, authorization, x_api_token, session)` 解析顺序：
  1. 若请求显式携带 `Authorization: Bearer` 或 `X-Api-Token`，优先走现有 `local_credentials.authenticate(token)`（100% 兼容现有自动化测试与 CLI 脚本）；
  2. 否则读取 Session Cookie（`__Host-cp_session` / `cp_session`）→ 若为写方法先做 CSRF Origin/Referer 校验 → 查 `auth_sessions` 校验未过期（PAT 会话同步校验对应 `LocalCredential` 未吊销/未过期）→ 返回对应 `AuthenticatedPrincipal`；
  3. 两者均缺失或失效 → 抛出 `401 Unauthorized`。
- `ApiRateLimitMiddleware._subject` 同步传入 `request` 到 `require_auth`，无缝支持 Cookie 会话限流隔离。
- `deps.get_workspace` 策略：
  - `is_owner=True`：允许通过 `X-Workspace` 在 `personal`、`demo` 及自建工作区之间切换（排除他人租户工作区）；
  - `is_owner=False`：允许访问本人绑定的 `workspace_id`；当显式传 `X-Workspace: demo` 时允许只读浏览 `demo`（写请求返回 `403` 防止普通用户污染共享 Demo）。

### 3.4 认证与 OAuth API 清单（`server/app/api/v1/auth.py`）
| 路由 | 方法 | 鉴权 | 功能说明 |
| --- | --- | --- | --- |
| `/api/v1/auth/providers` | `GET` | 公开 | 返回 `{ registration_enabled, has_any_account, oauth: [{ id, name, flow, enabled }] }`（仅含 `enabled=true` 的已配置平台） |
| `/api/v1/auth/register` | `POST` | 公开 | `{ username, password, remember_me? }` → 建号（首个原子认领 `personal`）、置 Cookie、返回 `{ account, workspace, recovery_code, requires_onboarding: true }` |
| `/api/v1/auth/login` | `POST` | 公开 | `{ username, password, remember_me? }` → 校验、置 Cookie、返回 `{ account, workspace }` |
| `/api/v1/auth/pat-login` | `POST` | 公开 | `{ workspace, token }` → 校验 `LocalCredential` + workspace 归属、签发短期 Cookie 会话（`auth_method="pat"`）、返回 `{ account, workspace }` |
| `/api/v1/auth/recover` | `POST` | 公开 | `{ username, recovery_code, new_password }` → 校验恢复码、改密、轮换新恢复码、吊销旧会话、置新 Cookie |
| `/api/v1/auth/me` | `GET` | `require_auth` | 返回 `{ authenticated: true, account, workspace, auth_method, is_owner, identities }` |
| `/api/v1/auth/logout` | `POST` | `require_auth` | 删除当前 `auth_sessions` 记录并清除 Cookie |
| `/api/v1/auth/password` | `POST` | `require_auth` | `{ current_password?, new_password }` → 校验旧密（纯 OAuth 首次设密无需旧密）、更新哈希、吊销**其他**所有会话 |
| `/api/v1/auth/identities` | `GET` | `require_auth` | 列出当前账号已绑定及系统已启用的第三方平台 |
| `/api/v1/auth/identities/{provider}` | `DELETE` | `require_auth` | 解绑指定平台（若 `password_hash is None` 且为最后一个身份则拒绝返回 `400`，防止自我锁死） |
| `/api/v1/auth/oauth/{provider}/start` | `GET` | 公开 / 登录态（`intent=link`） | 生成 PKCE `code_verifier` + `state` 入 `oauth_states`；支持 `?format=json`（供微信扫码弹层获取授权 URL/二维码参数）或 302 重定向到 Google / 微信 / GitHub |
| `/api/v1/auth/oauth/{provider}/callback` | `GET` | 公开 | 校验一次性 `state` → 换取 Access Token / ID Token → 查 `user_identities` 登录、绑定或自动建号（首个同样认领 `personal`）→ 置 Cookie 并 302 回 `/onboarding`（新号）或 `/chat`（老号）或 `/settings?tab=account&linked=...`（绑定态） |

**OAuth 环境变量配置（`server/app/config.py`，零配置时安全静默关闭）**：
- `AUTH_ALLOW_REGISTRATION: bool = True`
- `AUTH_PUBLIC_ORIGIN: str = ""`（回调基准域名，未设时自动依据请求 `Origin` / `Host` 推导）
- `AUTH_SESSION_SECRET: str = ""`
- `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`
- `WECHAT_APP_ID` / `WECHAT_APP_SECRET`
- `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`

### 3.5 双轨 LLM 解析与 Onboarding 持久化
- **工作区级 LLM 配置与共享默认开关（`server/app/services/llm.py` & `server/app/api/v1/settings.py`）**：
  - 新增工作区专属加密存储：`AppSetting` key = `f"ws:{workspace.id}:llm"`（复用 `secret_storage.seal_setting / open_setting` 路径绑定 Fernet 加密，绝不写入 `Workspace.preferences` 或导出 JSON）；
  - 新增全局共享开关：`AppSetting` key = `"llm_sharing"` → `{ "enabled": bool, "per_workspace_daily_limit_cny": str }`（默认 `enabled: false`，由 Owner 在设置页开关）；
  - 解析优先级 `resolve_workspace_llm_config(workspace_id, is_owner)`:
    1. 工作区 BYOK（`ws:{workspace_id}:llm`）→ `source="byok"`；
    2. Owner 全局配置（`AppSetting("llm")` 或环境变量）：若 `is_owner=True` 或 `llm_sharing.enabled=True` → `source="owner_default" | "shared"`（非 Owner 调用经 `PrivateModelCall` 按 `workspace_id` 强制扣减单工作区日预算）；
    3. 否则 `source="none"`（未就绪）。
  - 接口扩展：
    - `GET /api/v1/settings/workspace-llm` / `PUT /api/v1/settings/workspace-llm` / `DELETE /api/v1/settings/workspace-llm` / `POST /api/v1/settings/workspace-llm/test`（任意已登录用户在本人工作区可读写自己的 BYOK 并测通；绝不回显 API Key）；
    - `GET /PUT /api/v1/settings/llm-sharing`（仅 `require_local_owner`，控制是否允许普通注册用户共享全局默认模型及单工作区日上限）。
- **Onboarding & Checklist 状态接口（`server/app/api/v1/onboarding.py`）**：
  - 存储路径：`Workspace.preferences["onboarding"]`：
    ```json
    {
      "version": 1,
      "wizard_completed_at": null,
      "wizard_skipped_at": null,
      "tour_completed_at": null,
      "tour_skipped_at": null,
      "checklist_dismissed": false,
      "focus_domains": ["rag", "harness", "ctx"]
    }
    ```
  - `GET /api/v1/onboarding/state`：一次性返回：
    - `onboarding`: 上述偏好对象 + `should_show_wizard`（对通过新注册创建的账号，只要 `wizard_completed_at` 与 `wizard_skipped_at` 均为空即返回 `true`，即使接管了已有数据的 `personal` 也完整走一遍，对齐 Q13=B；对纯 PAT 老会话若工作区已有对话历史则默认免打扰）+ `should_show_tour`；
    - `workspace`: `{ slug, name, target_role, target_level, is_demo, has_existing_profile }`（用于 Step 2 自动预填与提示）；
    - `llm`: `{ configured, source: "byok"|"owner_default"|"shared"|"none", provider, model, daily_limit_cny, presets }`（用于 Step 3 自适应绿灯或一键粘贴 BYOK）；
    - `checklist`: 真实后端聚合的 4 项完成状态：`{ role_configured, model_ready, first_practice_done, material_or_competency_checked }`。
  - `PATCH /api/v1/onboarding/state`：支持按步骤提交 `action`: `"complete_step2"`（同步写 `target_role` / `target_level` / `focus_domains`）、`"complete_wizard"`、`"skip_wizard"`、`"complete_tour"`、`"skip_tour"`、`"dismiss_checklist"`、`"reset_all"`（供设置页与 `⌘K` 重播）。

---

## 4. 前端交互与组件架构（`web/src/interview/`）

### 4.1 目录与模块隔离（单一职责）
```text
web/src/
├── api/
│   ├── localTransport.ts        # 所有请求自动携带 credentials: "include"；保留 X-Api-Token 兼容
│   └── auth.ts                  # /api/v1/auth/* 与 /api/v1/onboarding/* 强类型客户端
├── interview/
│   ├── auth/
│   │   ├── AuthGate.tsx         # 替代旧 WorkspaceLogin：在 InterviewAppearance 内渲染，先探 /auth/me 恢复会话
│   │   ├── AuthStage.tsx        # 桌面 56/44 Split Stage（左 EvidenceGauge 闭环仪表 + 右毛玻璃主卡）+ 移动 390 单卡
│   │   ├── AccountForm.tsx      # 登录 / 注册（NIST 简化 ≥8 位 + 3 档色条 + 首账号提示）+ OAuth 动态按钮条
│   │   ├── RecoveryCeremony.tsx # 32 位 4×8 分组恢复码展示、复制、下载 .txt 与确认进入向导
│   │   ├── PasswordResetView.tsx# 用户名 + 恢复码重置密码视图
│   │   ├── DeveloperPatView.tsx # Workspace 快捷胶囊（personal/demo/自定义）+ PAT 粘贴清理 + CLI 指引
│   │   ├── WeChatQrModal.tsx    # 应用内微信扫码弹层（倒计时 / 刷新 / 状态反馈）
│   │   └── auth.css             # 100% 消费 --cp-* 双主题 Token，与旧 components.css 彻底隔离
│   ├── onboarding/
│   │   ├── OnboardingWizard.tsx # /onboarding 路由：3 步 60 秒向导（Step 1 闭环 / Step 2 岗位 / Step 3 双轨模型）
│   │   ├── SpotlightTour.tsx    # 5 步聚光灯遮罩与锚定气泡（Desktop 实时 getBoundingClientRect + ResizeObserver；Mobile ≤768px Bottom Sheet）
│   │   ├── GettingStartedChecklist.tsx # 左栏底部/空态 4 项状态驱动上手清单（可收起/永久关闭）
│   │   ├── FirstActionStarters.tsx     # 极净空态 3 张一键起步推荐卡（1 题摸底 / 模拟面试 / 导入材料）
│   │   └── onboarding.css       # 光学微光聚光灯环、spring 动效与 prefers-reduced-motion 降级
│   └── settings/
│       └── AccountSecuritySection.tsx  # 嵌入 InterviewSettings：修改密码、已绑定 Google/微信/GitHub 绑定解绑、重播向导与导览、Owner 共享模型开关
```

### 4.2 关键 UX 细节与边界处理
1. **无闪烁会话恢复**：`AuthGate` 挂载先请求 `GET /api/v1/auth/me`（带 `credentials: "include"`），恢复期展示符合当前浅/深主题的极简 `BrandEmblem` 呼吸加载态，不再渲染老版白底黑字裸 `<p>`。
2. **离线播客身份无缝迁移**：`podcastOfflineIdentity.ts` 新增 `recordAuthenticatedDeviceSession(accountKey)`，Cookie 登录成功或恢复 `/auth/me` 时以 `account:{id}:{workspace_id}` 同步设备离线隔离键，退出登录时统一清理。
3. **Spotlight 聚光灯 5 步锚点规范（`data-tour-id`）**：
   - Stop 1 `data-tour-id="composer"`：极净对话画布与 `/` 快捷指令；
   - Stop 2 `data-tour-id="composer-pills"`：按需召唤工业仪器（压力旋钮 / 6 题型出卷舱 / 通勤播客）；
   - Stop 3 `data-tour-id="cmdk-trigger"`：全局快速跳转 `⌘K`（移动端自动跳过或切换至顶部抽屉键 `data-tour-id="mobile-drawer-trigger"`）；
   - Stop 4 `data-tour-id="sidebar-nav"`：四大工作区与可折叠侧栏（对话 / 资料库与面经审核 / 能力对标 `UNKNOWN ≠ 0` / 设置）；
   - Stop 5 `data-tour-id="topbar-tasks-account"`：后台任务消息中心与账号安全（切换 Demo / 绑定第三方 / 随时重播导览）。
   - 若某步目标 DOM 不可见或已卸载，聚光灯优雅回退至居中无锚点卡片而不崩溃；窗口 resize / scroll 实时重算位置；支持 `ArrowLeft` / `ArrowRight` / `Escape` 键盘全控与焦点陷落（Focus Trap）。
4. **`⌘K` 与设置页重播入口**：
   - 在 `CommandPalette.tsx` 新增命令：「重新体验 60 秒就绪向导」「重播界面导览」；
   - 在 `InterviewSettings.tsx` 账号安全区新增同样入口及第三方平台绑定/解绑卡片、修改密码表单与安全退出按钮。

---

## 5. 验证与验收标准

1. **后端隔离测试（`python run_isolated_tests.py`）**：
   - `test_unified_auth.py`：注册（首个原子认领 `personal` + 并发竞态仅产生 1 个 Owner + 后续隔离工作区）、密码 NIST 规则（8 位放行、弱口令/同用户名拦截）、登录（7d/30d HttpOnly Cookie 属性、恒定耗时防枚举、429 节流含 `Retry-After`）、恢复码重置与轮换、改密踢出其他设备、PAT 登录与 `X-Api-Token` 向后兼容、CSRF Origin 拦截、普通用户不可越权访问 `personal` 或 `/ops/*`。
   - `test_oauth_providers.py`：`/auth/providers` 动态显隐、Google / WeChat / GitHub OAuth Start+PKCE+Callback（使用受控 HTTP Mock 覆盖新号自动注册、老号登录、已登录绑定、解绑防锁死保护、`state` 防重放）。
   - `test_workspace_llm_and_onboarding.py`：BYOK Fernet 加密隔离、Owner 共享默认模型开关与单工作区日限额、`GET/PATCH /onboarding/state` 与 4 项清单真实聚合、首注册接管 `personal` 预填且触发向导。
2. **前端静态与单测（`npm run typecheck`, `npm test`, `npm run build`）**：
   - 新增 `AuthGate` / `AccountForm` / `RecoveryCeremony` / `DeveloperPatView` / `OnboardingWizard` / `SpotlightTour` / `GettingStartedChecklist` 单测（含中英双语、浅/深双主题、键盘导航、`prefers-reduced-motion`）。
3. **隔离实例端到端浏览器验收（Desktop 1440 Light/Dark + Mobile 390）**：
   - 启动隔离测试库 + 后端 + 前端回环实例；
   - 完整走通：访问登录页（验证 Split Stage 浅/深切换 + 开发者 PAT Tab）→ 注册首个账号（验证 NIST 8 位密码 + 32 位恢复码复制/确认）→ 3 步 Onboarding 向导（岗位校准 + 模型就绪）→ 5 步 Spotlight 聚光灯导览（含键盘切换）→ 空态 3 张首动卡 + 上手清单状态验证 → 刷新页面验证 HttpOnly Cookie 免重登 → 退出登录并重新用账号密码登录 + 设置页重播导览；
   - 验证移动端 390 视口下登录单卡、向导与 Bottom-Sheet 导览零横向溢出与重叠。

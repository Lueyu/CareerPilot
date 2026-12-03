# CareerPilot v4.7 · 登录认证界面工业级打磨与共享底座增强设计规格

> **日期**：2026-12-03  
> **基线提交**：`origin/dev` (`36e87bd`)  
> **开发分支**：`feat/auth-ui-polish`（基于最新 `dev`）  
> **范围定位**：以 `web/src/interview/auth/*` 为主，向后兼容升级共享底座（`tokens-v4.css`、`base.css`、`index.html`、`Topbar.tsx`、`appearance.tsx`、`Icon.tsx`、`EvidenceGauge.tsx`、`kit.css`），不同步改动 Figma 画板或其他业务页面结构。

---

## 1. 背景与 34 项审查基线收敛

针对 34 项 UI/UX 系统化打磨清单，经逐行核对 `origin/dev` (`36e87bd`) 源码与 WCAG 2.1 数学对比度计算，结论如下：

- **23 项实锤待修**：布局偏移 CLS（#1/#2/#3/#4/#13/#19）、暗色非文本对比度与层级发虚（#5/#7/#11/#12/#25）、色盲辅助（#8）、焦点可见性（#9）、点击热区尺寸（#10）、图标库与线宽混用（#14）、圆角/字阶 Token 散落（#15/#16）、表单校验时机（#17）、加载态防并发切换（#20）、隐私默认勾选（#22）、主题首屏闪烁 FOUC（#26）、窄屏与 200% 缩放边界（#28/#29/#30）、动效与按压微交互（#31/#32）。
- **7 项代码已实现/误报（仅修复其中挖出的 4 个真实边界缺口）**：
  - `#6` 占位符当标签：输入框已有 `<label htmlFor>`；**真实缺口**：`DeveloperPatView` 非自定义工作区时 `htmlFor="cp-pat-ws"` 悬空。
  - `#18` 密码眼睛切换：3 处表单已实现；补 `aria-pressed` 同步屏幕阅读器状态。
  - `#21` 回车提交：3 处表单已用原生 `<form onSubmit>`。
  - `#23` 恢复码仪式：`RecoveryCeremony` 已实现分组/复制/下载/确认门禁；**真实缺口**：非安全上下文 `clipboard.writeText` 失败被静默吞掉、复选框未复用统一视觉框、一次性提示缺强视觉警示徽标。
  - `#24/#27` 纯黑光晕与刺眼弧线：暗色画布已是 `#101016` 近黑，语义色已是低刺眼色相。
  - `#33` 进度环 `4/6` 骨架屏：左侧仪表为静态示例数据；**真实缺口**：`AuthGate` 退出登录时先切回登录态再异步拉 `providers()`，导致 OAuth 按钮二次弹出引发 CLS。
  - `#34` 文案标点：`AccountForm` 已使用全角 `忘记密码？`；顺带巡检 `auth/*` 全量中文文案标点一致性。

---

## 2. 五大核心设计方案

### 2.1 零跳动布局架构（#1 / #2 / #3 / #4 / #13 / #19 / #33）

1. **右侧面板稳锚**：`.cp-auth-panel` 取消 `justify-content: space-between` 居中浮动，改为顶部对齐流式布局（固定 topbar，卡片通过 `margin-block: clamp(1rem, 4vh, 2.75rem) auto` 固定上锚点，底部 `.cp-auth-fineprint` 自然置于下缘），切换任何模式时卡片顶边纹丝不动。
2. **稳定卡片最小高度与主按钮锚定**：
   - 桌面端（`> 1120px`）`.cp-auth-card` 设 `min-height: 36.5rem`（可覆盖登录、注册含强度条与确认密码、密码重置、PAT 与恢复码仪式）；
   - `.cp-auth-form` 采用 `flex: 1; display: flex; flex-direction: column;`；将 `.cp-auth-submit-zone`（含固定高度错误槽 + 主提交按钮）设 `margin-top: auto`，使登录↔注册切换时主提交按钮纵坐标保持稳定（位移 ≤ 2px），不产生 jump cut。
   - 不在登录态强塞空白占位框，保留干净表单节奏。
3. **不挤位错误提示槽（#19）**：
   - 在提交按钮正上方设置 `.cp-auth-alert-slot`（`min-height: 3.25rem`，无错误时 `visibility: hidden` 但保留几何空间，有错误时淡入 `.cp-auth-alert`，内部开启 `overflow-wrap: anywhere` 防长错文溢出 #29）。
   - 错误触发或清除时，主提交按钮纵坐标位移严格为 **0px**。
4. **滚动条与折行稳定（#3 / #4）**：
   - `web/src/styles/base.css` 在 `html` 设置 `scrollbar-gutter: stable`；`.cp-auth-root` 保持 `scrollbar-gutter: stable`。
   - `.cp-auth-card-head p` 与 `.cp-auth-strength-note` 预留 `min-height`（2 行 / 1.5 行安全高度），防中英切换或强度文案变化撑高容器。
5. **退出登录 OAuth 防抖动（#33）**：
   - `AuthGate.tsx` 中 `signOut` 保留内存中的 `providers` 状态（不清空），仅静默后台刷新，避免退出后 OAuth 区块异步插入造成跳动。

### 2.2 双主题 Token 增强、对比度达标与首屏防闪烁（#5 / #7 / #11 / #12 / #15 / #16 / #25 / #26）

1. **向后兼容扩展 `web/src/interview/styles/tokens-v4.css`**（严格遵守既有 `interview-kit-v4.test.mjs` 的全部既有 Token 值与浅深双主题配对契约）：
   - 保持既有 Light/Dark 断言 Token 原值不变，升级暗色 `--cp-text-muted` 至 `#9898aa`（在玻璃卡上对比度由 `4.98:1` 提升至 **`6.32:1`**，在凹槽上 **`6.88:1`**）。
   - 浅深成对新增语义 Token：
     - `--cp-text-placeholder`：Light `#63636d` (`5.81:1`) / Dark `#8e8ea0` (`4.99:1`)
     - `--cp-border-control`：Light `rgba(24, 24, 27, 0.22)` / Dark `rgba(255, 255, 255, 0.24)`
     - `--cp-border-control-hover`：Light `rgba(24, 24, 27, 0.38)` / Dark `rgba(255, 255, 255, 0.40)`
     - `--cp-surface-card`：Light `rgba(255, 255, 255, 0.84)` / Dark `rgba(26, 26, 38, 0.84)`
     - `--cp-surface-recessed`：Light `#e8e5dc` / Dark `rgba(8, 8, 13, 0.78)`
     - `--cp-surface-active`：Light `#ffffff` / Dark `#2b2b3e`
     - `--cp-border-active`：Light `rgba(75, 70, 200, 0.40)` / Dark `rgba(158, 154, 249, 0.56)`
     - `--cp-focus-ring`：Light `#4b46c8` / Dark `#a5a2ff`
     - `--cp-rim-elevated`：Light `inset 0 1px 0 rgba(255, 255, 255, 0.95)` / Dark `inset 0 1px 0 rgba(255, 255, 255, 0.14)`
   - 新增与主题无关的字阶 Token（`--cp-font-size-*`，使用 `rem`）：
     - `--cp-font-size-xs: 0.75rem` (12px)
     - `--cp-font-size-sm: 0.8125rem` (13px)
     - `--cp-font-size-base: 0.875rem` (14px)
     - `--cp-font-size-md: 0.9375rem` (15px)
     - `--cp-font-size-lg: 1.375rem` (22px)
     - `--cp-font-size-hero: clamp(1.75rem, 2.7vw, 2.375rem)`
2. **组件层级与激活态重构（#7 / #11 / #12 / #25）**：
   - `.cp-auth-card` 与 `.cp-auth-instrument-card` 改用 `--cp-surface-card` + `--cp-border-control` + `--cp-rim-elevated`，在暗色背景下不再依赖失效的黑色阴影区分层级。
   - `.cp-auth-pat-trigger`（开发者令牌登录）改用 `--cp-bg-surface` + `--cp-border-control`，hover 升至 `--cp-border-control-hover`。
   - `.cp-auth-seg`（账号登录 / 创建新账号）与 `.cp-auth-theme-pill`（陶瓷浅 / 曜石深）：轨道改用 `--cp-surface-recessed` + `--cp-border-control`；激活项 `.is-active` 改用 `--cp-surface-active` + `1px solid var(--cp-border-active)` + 清晰选中高亮，主题切换激活项同步给图标上品牌强调色 `--cp-accent-text` 并加选中视觉点/边线指示。
3. **圆角 Token 收敛（#15）**：`auth.css` 中全部 11 种散落圆角收敛为 `--cp-radius-xs` (4px)、`--cp-radius-sm` (8px)、`--cp-radius-md` (12px)、`--cp-radius-lg` (16px)、`--cp-radius-xl` (22px)、`--cp-radius-full` (9999px)。
4. **首屏零闪烁 FOUC（#26）**：
   - 在 `web/index.html` `<head>` 中加入轻量同步内联脚本（无外部依赖、`<15` 行），复用与 `client.ts`/`appearance.tsx` 一致的存储键解析逻辑（读取 `cp-workspace` 决定 `cp-theme` 或 `cp-theme:<workspace>`，支持 `'light' | 'dark' | 'system'` 回退 `matchMedia('(prefers-color-scheme: dark)')`），首帧绘制前同步设置 `document.documentElement.dataset.theme` 与 `style.backgroundColor`（`#101016` / `#f6f5f0`）。
   - `Topbar.tsx` 的 `currentTheme()` 与 `appearance.tsx` 对 `'system'` 与默认主题的判定保持一致，消除首次刷新先黑后白或先白后黑的闪屏。

### 2.3 无障碍、图标库统一与点击热区（#6 / #8 / #9 / #10 / #14 / #18 / #23）

1. **全量焦点可见性（#9）**：
   - 为 `auth.css` 中全部可聚焦控件（`.cp-auth-util-btn`、`.cp-auth-theme-pill button`、`.cp-auth-seg button`、`.cp-auth-link-btn`、`.cp-auth-eye-btn`、`.cp-auth-primary-btn`、`.cp-auth-secondary-btn`、`.cp-auth-oauth-btn`、`.cp-auth-pat-trigger`、`.cp-auth-ws-pill`、`.cp-auth-cli-details summary`、`.cp-auth-checkbox-label`）添加统一 `:focus-visible { outline: 2px solid var(--cp-focus-ring); outline-offset: 2px; }`。
   - `.cp-auth-input:focus-visible` 保留 `outline: 2px solid var(--cp-focus-ring); outline-offset: 1px;`（兼容 Windows 高对比度模式，不再用裸 `outline: none` 抹除）。
2. **点击热区达标（#10）**：
   - 桌面端：`.cp-auth-util-btn`、`min-height: 32px`；`.cp-auth-theme-pill button`、`min-height: 28px`（外胶囊总高 36px）；`.cp-auth-link-btn` 通过 `min-height: 32px; padding: 4px 6px; margin: -4px -6px;` 扩展热区而不破坏行高对齐；`.cp-auth-checkbox-label` `min-height: 32px`；`.cp-auth-eye-btn` `34×34px`。
   - 移动端（`@media (max-width: 768px)`）：全部按钮、复选框、链接与胶囊按钮提升至 `min-height: 44px`。
3. **图标库完全统一（#14）**：
   - `web/src/interview/kit/Icon.tsx` 新增 `eye` (`Eye`)、`eye-off` (`EyeOff`)、`shield-check` (`ShieldCheck`)、`terminal` (`Terminal`)、`globe` (`Globe`)，统一 `lucide-react` `strokeWidth={1.5}`。
   - `web/src/interview/auth/OAuthIcons.tsx` 移除手写 UI SVG（`EyeToggleIcon`、`ShieldCheckIcon`、`TerminalPromptIcon`、`GlobeSmallIcon`），仅保留第三方品牌商标（`GoogleBrandIcon`、`WeChatBrandIcon`、`GitHubBrandIcon`）。
4. **`EvidenceGauge` 色盲无障碍（#8）**：
   - `web/src/interview/kit/EvidenceGauge.tsx` 新增可选属性 `showLegend?: boolean` 与 `legendLabels?: { pass: string; partial: string; gap: string; unknown: string }`（默认 `showLegend = false`，对既有 4 处调用和英文无汉字单测 100% 向后兼容）。
   - `AuthStage.tsx` 开启 `showLegend` 并传入双语 `legendLabels`，在仪表盘下渲染带图形符号的 4 态紧凑图例（`✓ 达标` / `◐ 部分` / `! 待补` / `◌ 未知`）。
   - `web/src/interview/kit/kit.css` 为弧段增加非颜色视觉编码：`PASS` 实线、`PARTIAL` 长虚线 (`stroke-dasharray: 18 4`)、`GAP` 短点划 (`stroke-dasharray: 7 4`)、`UNKNOWN` 细点线 (`stroke-dasharray: 3 5`)。
5. **边缘无障碍修复（#6 / #18 / #23）**：
   - `DeveloperPatView.tsx`：非 `custom` 模式下将工作区标题渲染为 `<span className="cp-auth-field-label">`（配合 `role="group"` 的 `aria-labelledby`），仅 `custom` 输入框挂载时使用 `<label htmlFor="cp-pat-ws">`。
   - 所有密码/令牌显隐按钮补充 `aria-pressed={showPassword}`。
   - `RecoveryCeremony.tsx`：保留语义化原生 `<input type="checkbox">`（以 `sr-only` 视觉隐藏 + 统一 `.cp-auth-check-box` 渲染，保持 `AccountForm` 一致外观且兼容测试与键盘操作）；复制失败时显示明确错误提示“自动复制受限，请直接全选下方恢复码或下载 `.txt` 备份”；顶部补强一次性警示徽标。

### 2.4 表单状态机、安全默认项与微交互（#17 / #20 / #22 / #31 / #32 / #34）

1. **Reward-Early, Punish-Late 校验时机（#17）**：
   - `AccountForm.tsx` 引入 `touched: { username: boolean; password: boolean; confirm: boolean }` 与 `submitted: boolean`（切换 `login ↔ register` 时重置）：
     - **注册用户名**：一旦格式合法立即显示柔和 `✓ 格式合法`；非法时仅在 `touched.username || submitted` 后显示警告提示，随后输入实时消错。
     - **密码强度条**：始终实时更新长度与档位，但在 `!touched.password && !submitted` 且 `0 < len < 8` 时使用中性提示态（`.is-pending`，不标红），仅当 `touched.password || submitted` 仍 `< 8` 位才切 `.is-weak` 警示红。
     - **确认密码**：在 `touched.confirm || submitted || (confirmPassword.length >= password.length && confirmPassword.length > 0)` 时即时校验一致性，一致即显示柔和确认或消除错误。
     - **登录空值拦截**：点击提交若用户名或密码为空，直接本地报错至固定错误槽并聚焦首个空输入框，不发网络请求。
   - `PasswordResetView.tsx` 同步采用相同的 `touched` 温和密码强度反馈与空值前置校验。
2. **加载态与防重复提交（#20）**：
   - 提交按钮增加 `aria-busy={busy}` 与内联轻量 `.cp-auth-spinner` 旋转环；`busy === true` 时禁用 Tab 切换、OAuth、PAT 与忘记密码跳转，防止请求在途切态产生竞态。
3. **隐私默认项（#22）**：
   - `AccountForm.tsx` 将 `rememberMe` 初始值由 `true` 改为 `false`（默认 7 天 HttpOnly 会话；用户主动勾选延长至 30 天）。
4. **微交互与动效收敛（#31 / #32 / #34）**：
   - 移除 `auth.css` 全部 `transition: all`，显式声明 `background-color, border-color, color, box-shadow, transform` 并统一走 `--cp-dur-fast` / `--cp-dur-base` + `--cp-ease-out` / `--cp-spring`。
   - 补全未选中 Tab、未选中主题胶囊、次级/OAuth/PAT/工作区胶囊按钮的 `:hover` 与 `:active` 按压反馈。
   - 全量巡检 `web/src/interview/auth/*` 中文文案标点统一全角。

### 2.5 响应式断点与 200% 缩放（#28 / #29 / #30）

- 将左右分栏收敛断点由 `1040px` 调整为 `1120px`，避免 `1041–1120px`（含桌面 125–150% 缩放）下左侧仪表与右侧卡片挤压。
- 在 `<= 1120px` 隐藏左侧重舞台的同时，在移动端品牌行下方新增一行精简价值副标（`.cp-auth-mobile-tagline`：“真实作答 · 诚实证据闭环” / “Real answers · Honest evidence loop”），保留首屏直达表单的速度又不丢产品定位。
- 全部字号与关键间距迁至 `rem`，保障 200% 浏览器字体/页面缩放无横向溢出。

---

## 3. 验收标准

1. **自动化单测**：`npm --prefix web test`（含 `auth-and-onboarding.test.mjs`、`interview-kit-v4.test.mjs` 与新增全部断言）全部通过，`npm --prefix web run typecheck` 与 `npm --prefix web run build` 零错误通过。
2. **真实无头浏览器（Playwright）量化验收**：
   - 桌面 1440×900 深色/浅色下切换「账号登录 ↔ 创建新账号」及触发登录报错，实测 `.cp-auth-primary-btn` 纵坐标 `getBoundingClientRect().top` 位移 ≤ 2px（报错位移 = 0px），且页面 `scrollWidth <= clientWidth`；
   - 浅色模式下整页刷新无暗色首屏闪屏（`<html data-theme="light">` 首帧即命中）；
   - 1024×768、390×844 及 200% 缩放下无横向溢出，全部交互按钮热区达标；
   - 保存深浅主题实屏截图于 `.agent-runs/20261203-auth-ui-polish/` 留档核验。

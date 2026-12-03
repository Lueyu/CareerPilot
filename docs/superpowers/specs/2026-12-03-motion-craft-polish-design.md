# CareerPilot v4.7 · 克制高质感微动效与空间连续性设计规格

> **日期**：2026-12-03  
> **基线提交**：`dev` (`c723b81`)  
> **开发分支**：`feat/motion-craft-polish`  
> **调性原则**：Linear / macOS 精密仪器 × Liquid Glass——零外部动画库（不引入 `framer-motion`）、高阻尼零玩具感（统一 `--cp-spring: cubic-bezier(0.22, 1, 0.36, 1)`）、只动 `transform`/`opacity`、全量受 `prefers-reduced-motion: reduce` 降级保护。

---

## 1. 范围边界与克制负清单

### 本次纳入的 4 组高质感动效
1. **工作台侧边栏空间连续性（`InterviewShell.tsx` + `interview.css`）**：
   - 悬浮滑动高亮胶囊（`.ia-nav-hover-pill`）：鼠标/键盘焦点在导航项间移动时，通过 `transform: translate3d(...)` 丝滑跟随；悬浮当前激活项或离开导航区时柔和淡出；不右移文字（原地稳定）。
   - 激活态左侧垂直指示条（`.ia-nav-active-bar`）：3px 宽圆角靛蓝竖条（`--cp-accent-solid` / 暗色 `--cp-accent-text`），随路由切换沿 Y 轴平滑滑动到当前激活页签；完整兼容展开与折叠态侧栏（`data-rail-collapsed="true"`）。
2. **登录页分段控件滑块统一（`AccountForm.tsx` + `AuthStage.tsx` + `auth.css`）**：
   - 「账号登录 / 创建新账号」（`.cp-auth-seg`）与「陶瓷浅 / 曜石深」（`.cp-auth-theme-pill`）由背景色瞬切升级为与 `LiquidSegmented` 一致的纯 CSS 滑动拇指（`.cp-auth-seg-thumb` / `.cp-auth-theme-thumb`，`transform: translateX(...)`）。
3. **核心仪表首次描边入场与首屏微入场（`EvidenceGauge.tsx` + `kit.css` + `auth.css`）**：
   - `EvidenceGauge` 首次挂载时，`PASS` 实线弧段按精确弧长（`--cp-arc-len`）执行单次 `stroke-dashoffset` 描边绘制（`460ms ease-out`），`PARTIAL`/`GAP`/`UNKNOWN` 保留清晰非颜色虚线编码并以 `45ms` 节拍柔和显现（绝不循环呼吸）。
   - 登录页左侧 `01 / 02 / 03` 闭环步骤仅首屏执行一次极轻上浮淡入（`6px`、`45ms` 阶梯、`280ms`），切 Tab 不重播。
4. **主题平滑过渡、干脆图标切换与极克制暗色微光（`appearance.tsx` + `tokens-v4.css` + `useCursorSpotlight.ts` + `auth.css` + `onboarding.css`）**：
   - 点击切换「陶瓷浅 ↔ 曜石深」时，临时启用 `data-theme-transition="true"`（`240ms` 后自动清除），为画布与表面卡片提供 `220ms` 柔和色彩过渡（不加亮度闪光）。
   - 密码显隐眼睛图标与复选框勾选采用 `140ms` 干脆 `scale(0.78→1) + opacity` 切换（零 `blur`，小图标保持锐利）。
   - 新增可复用 `useCursorSpotlight` Hook，仅在暗色模式 + 桌面细指针（`hover: hover` & `pointer: fine`）下为 3 处核心玻璃卡（登录页左侧仪表卡、右侧认证卡、工作台起步推荐卡）叠加极微弱（`opacity ≤ 0.08`）径向玻璃微反光；非点击展示卡不加 Hover Lift。

### 明确不加（负清单）
- 流光跑马灯边框、持续漂浮 `blur(80px)` 极光光球、按钮/进度环霓辉持续呼吸、不可点击展示卡悬浮上浮、图标 `blur(4px)` 切换、果冻大过冲（`cubic-bezier(0.34, 1.56, ...)`）、复制涟漪爆炸、额外 HTML 勾选表。

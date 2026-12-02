import { useLocale } from "../../i18n";
import { Icon } from "../kit/Icon";
import type {
  MockConditionalState,
  ProjectSubagentState,
  SessionActiveMode,
  WorkflowRun,
} from "./model";

interface ConditionalWorkflowBannerProps {
  activeMode?: SessionActiveMode;
  workflowRun?: WorkflowRun;
  projectState?: ProjectSubagentState;
  liveConditional?: (MockConditionalState | ProjectSubagentState) | null;
  disabled?: boolean;
  onExitMode?: () => void;
}

export function ConditionalWorkflowBanner({
  activeMode = "free",
  workflowRun,
  projectState,
  liveConditional,
  disabled = false,
  onExitMode,
}: ConditionalWorkflowBannerProps) {
  const locale = useLocale();
  const en = locale === "en";
  const copy = (zh: string, enText: string) => (en ? enText : zh);

  if (activeMode === "free") return null;

  let pillLabel: string;
  let title: string;
  let reason: string;
  let badgeText: string;
  let exitLabel: string;
  let variantClass = "cp-cond-banner--mock";

  if (activeMode === "mock") {
    const cs: MockConditionalState | undefined =
      (liveConditional &&
      liveConditional.mode === "mock_adaptive" &&
      (workflowRun === undefined || (liveConditional as MockConditionalState).step === workflowRun.current)
        ? (liveConditional as MockConditionalState)
        : undefined) ??
      (workflowRun?.conditional_state?.step === workflowRun?.current
        ? workflowRun?.conditional_state
        : undefined);
    const rev = workflowRun?.revision ?? 1;
    const stageIdx = Math.min((workflowRun?.current ?? 0) + 1, workflowRun?.steps?.length ?? 6);
    const stageTotal = workflowRun?.steps?.length ?? 6;
    const stageName = workflowRun?.steps?.[workflowRun.current] ?? copy("模拟面试", "Mock Stage");

    pillLabel = copy("显式会话态 · MOCK INTERVIEW", "EXPLICIT MODE · MOCK INTERVIEW");
    title = cs
      ? en
        ? cs.title_en
        : cs.title_zh
      : copy(
          `第 ${stageIdx}/${stageTotal} 阶段 · ${stageName} (条件状态机就绪)`,
          `Stage ${stageIdx}/${stageTotal} · ${stageName} (Conditional Graph Active)`,
        );
    reason = cs
      ? en
        ? cs.reason_en
        : cs.reason_zh
      : copy(
          "基于确定性作答信号自动判定追问、脚手架提示或过关推进",
          "Deterministic answer signals govern probing, scaffold hints, and stage transitions",
        );
    badgeText = `${cs?.badge_code ?? `STAGE_${stageIdx} -> INIT`} (rev=${rev})`;
    exitLabel = copy("退出面试态", "Exit interview mode");
  } else if (activeMode === "interview") {
    pillLabel = copy("显式会话态 · INTERVIEW DRILL", "EXPLICIT MODE · INTERVIEW DRILL");
    title = copy(
      "多轮考官追问训练 · 显式会话粘性保护中",
      "Multi-Turn Interviewer Probing · Explicit Session Mode",
    );
    reason = copy(
      "解释思路或反问题意边界不会误退面试态；仅通过右侧按钮或显式退出指令切换",
      "Clarifying scope or explaining trade-offs stays in interview mode until explicitly exited",
    );
    badgeText = "MODE=INTERVIEW";
    exitLabel = copy("退出面试态", "Exit interview mode");
  } else {
    variantClass = "cp-cond-banner--project";
    const rev = projectState?.revision ?? 1;
    pillLabel = copy("显式会话态 · PROJECT SUBAGENT", "EXPLICIT MODE · PROJECT SUBAGENT");
    title = projectState
      ? en
        ? projectState.title_en
        : projectState.title_zh
      : copy(
          "项目代码深挖 · 只读子代理证据追踪",
          "Project Deep-Dive · Read-Only Subagent Evidence Trace",
        );
    reason = projectState
      ? en
        ? projectState.reason_en
        : projectState.reason_zh
      : copy(
          "按入口符号定位 → 调用链追踪 → STAR 答辩合成，严格区分仓库观察与候选人自述",
          "Symbol locate -> call-chain trace -> STAR synthesis with strict provenance",
        );
    badgeText = `${projectState?.badge_code ?? "INIT -> LOCATE"} (rev=${rev})`;
    exitLabel = copy("退出项目态", "Exit project mode");
  }

  return (
    <section
      className={`cp-cond-banner ${variantClass}`}
      aria-label={copy("显式会话模式与条件工作流状态", "Explicit session mode and conditional workflow")}
      data-testid="conditional-workflow-banner"
      data-active-mode={activeMode}
    >
      <span className="cp-cond-banner__pill">
        <Icon name="target" size={13} />
        <span>{pillLabel}</span>
      </span>

      <div className="cp-cond-banner__main">
        <strong className="cp-cond-banner__title">{title}</strong>
        <span className="cp-cond-banner__reason">{reason}</span>
      </div>

      <div className="cp-cond-banner__meta">
        <code className="cp-cond-banner__code cp-tabular">{badgeText}</code>
        {onExitMode && (
          <button
            type="button"
            className="cp-cond-banner__exit"
            disabled={disabled}
            onClick={onExitMode}
          >
            {exitLabel}
          </button>
        )}
      </div>
    </section>
  );
}

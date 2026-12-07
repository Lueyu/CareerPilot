import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { api, workspaceStorageKey, type DashboardData } from "../api/client";
import { useLocale } from "../i18n";
import { canInspectPromptDiagnostics, useWorkspaceSession } from "../components/WorkspaceLogin";
import { Icon } from "./kit/Icon";

const shanghaiDay = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

function readDismissed(key: string): boolean {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

export default function InterviewBrief() {
  const english = useLocale() === "en";
  const { isOwner, isDeveloper, accountTier, activeWorkspace } = useWorkspaceSession();
  const canInspectPrompt = canInspectPromptDiagnostics({
    isOwner,
    isDeveloper,
    accountTier,
    activeWorkspace,
  });
  const label = (zh: string, en: string) => (english ? en : zh);
  const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const titleId = `ia-brief-title-${safeId}`;
  const drawerId = `ia-brief-drawer-${safeId}`;

  const day = shanghaiDay.format(new Date());
  const dismissalKey = workspaceStorageKey("interview-brief-dismissed-" + day);
  const [dismissed, setDismissed] = useState(() => readDismissed(dismissalKey));
  const [expanded, setExpanded] = useState(false);
  const [dashboard, setDashboard] = useState<DashboardData>();

  useEffect(() => {
    setDismissed(readDismissed(dismissalKey));
  }, [dismissalKey]);

  useEffect(() => {
    if (dismissed) return;
    let active = true;
    void api
      .get<DashboardData>("/dashboard")
      .then((data) => {
        if (active) setDashboard(data);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [dismissed]);

  if (dismissed || !dashboard) return null;

  const pending = (dashboard.today_tasks ?? []).filter(
    (task) => !["DONE", "COMPLETED", "DISMISSED"].includes(task.status?.toUpperCase()),
  );
  const focus = (dashboard.domains ?? [])
    .flatMap(({ name, status, target_level, level }) =>
      status === "BELOW_TARGET" && target_level != null && level != null
        ? [{ name, gap: Number((target_level - level).toFixed(1)) }]
        : [],
    )
    .sort((a, b) => b.gap - a.gap)[0];
  const next = pending[0];
  const recent = (dashboard.recent_activity ?? []).slice(0, 3);

  const summaryText = next
    ? label(
        `今天还有 ${pending.length} 项任务，先从「${next.title}」开始`,
        `${pending.length} ${pending.length === 1 ? "task" : "tasks"} remaining today, start with "${next.title}"`,
      )
    : focus
      ? label(
          `「${focus.name}」尚未达到岗位目标，建议优先攻克`,
          `"${focus.name}" is below target — prioritize it today`,
        )
      : label(
          "今日暂无待办，可做一道短练习或在对话里设定备战目标",
          "No pending tasks today — try a quick practice or set a prep goal in chat",
        );

  const insightText = focus
    ? label(
        `最近的作答记录显示「${focus.name}」尚未达到岗位目标（差距 ${focus.gap} 级），可以把这项排在前面。`,
        `Recent answers show "${focus.name}" is below your target level (gap ${focus.gap}). Consider prioritizing it.`,
      )
    : next
      ? label(
          `今日待办共 ${pending.length} 项，完成后可在能力对标页核对最新进展。`,
          `${pending.length} ${pending.length === 1 ? "task" : "tasks"} queued today. Check Competency after completing them.`,
        )
      : label(
          "当前计划里暂无待办，可以在对话中设定目标岗位或导入面经开启训练。",
          "Your study queue is clear. Set a target role or import interview notes in chat to start.",
        );

  function dismissToday() {
    try {
      localStorage.setItem(dismissalKey, "1");
    } catch {
      /* Browser storage may be unavailable. */
    }
    setDismissed(true);
  }

  return (
    <section
      className="ia-brief"
      data-expanded={expanded ? "true" : "false"}
      aria-labelledby={titleId}
    >
      <div className="ia-brief-bar">
        <span className="ia-brief-icon" aria-hidden="true">
          <Icon name="sparkles" size={15} />
        </span>
        <span id={titleId} className="ia-brief-summary">
          {summaryText}
        </span>
        <div className="ia-brief-controls">
          <button
            type="button"
            className="ia-brief-toggle"
            aria-expanded={expanded}
            aria-controls={drawerId}
            onClick={() => setExpanded((current) => !current)}
          >
            <span>{expanded ? label("收起", "Collapse") : label("展开", "Expand")}</span>
            <Icon name="chevron" size={14} className={expanded ? "is-rotated" : undefined} />
          </button>
          <button
            type="button"
            className="ia-brief-dismiss"
            aria-label={label("今天不再显示", "Dismiss for today")}
            title={label("今天不再显示", "Dismiss for today")}
            onClick={dismissToday}
          >
            <Icon name="close" size={14} />
          </button>
        </div>
      </div>

      {expanded && (
        <div id={drawerId} className="ia-brief-drawer">
          <div className="ia-brief-meta">
            <strong className="ia-brief-heading">{label("今日聚焦", "Today's focus")}</strong>
            <small className="cp-tabular">
              {day} · {label("依据已保存的学习记录", "Based on saved study records")}
            </small>
          </div>
          <p className="ia-brief-insight">{insightText}</p>
          <div className="ia-brief-actions">
            <Link
              to={
                english
                  ? "/chat?topic=Job%20preparation%20plan"
                  : "/chat?topic=%E5%B2%97%E4%BD%8D%E5%A4%87%E6%88%98%E8%AE%A1%E5%88%92"
              }
            >
              {label("查看备战计划", "View prep plan")}
            </Link>
            {canInspectPrompt ? (
              <button
                type="button"
                onClick={() => window.dispatchEvent(new CustomEvent("interview-memory-open"))}
              >
                {label("打开记忆审核", "Open memory review")}
              </button>
            ) : (
              <Link to="/library/memory">
                {label("管理长期记忆", "Manage memory")}
              </Link>
            )}
          </div>
          {recent.length > 0 && (
            <div className="ia-brief-evidence">
              <small className="ia-brief-evidence-title">
                {label("最近学习依据", "Recent study evidence")}
              </small>
              <ul className="ia-brief-evidence-list">
                {recent.map((record) => (
                  <li key={record.kind + ":" + record.id}>
                    <span>{record.title}</span>
                    {record.score != null && (
                      <small className="cp-tabular">
                        {label(`${record.score} 分`, `${record.score} pts`)}
                      </small>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { useIsMobile } from "../mobile/useMobileViewport";
import {
  ButtonLink,
  chatLink,
  chatPromptLink,
  PanelTitle,
  QueryState,
  useAction,
  useRead,
} from "./ui";

export type CalendarPlanItem = {
  item_key: string;
  title: string;
  kind: string;
  est_minutes: number;
  status: string;
  action_url: string;
  completed_on?: string | null;
  stage?: string;
  criteria?: string;
  task_id?: number | null;
};

export type CalendarDay = {
  date: string;
  weekday: number;
  weekday_label: string;
  is_today: boolean;
  minutes: number;
  capacity_minutes: number;
  items: CalendarPlanItem[];
};

export type StudyPlanCalendar = {
  deadline: string;
  days_remaining: number;
  weekly_attainment_pct: number;
  weekly_completed_count?: number;
  weekly_total_count?: number;
  completed_count: number;
  total_count: number;
  today_iso: string;
  daily_minutes: number;
  overdue_count?: number;
  focus_domains?: string[];
  days: CalendarDay[];
};

type NaturalPlanResponse = StudyPlanCalendar & {
  applied?: {
    deadline?: string;
    daily_minutes?: number;
    focus_domains?: string[];
    instruction?: string | null;
  };
};

function shortDateLabel(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length === 3) return `${parts[1]}/${parts[2]}`;
  return isoDate;
}

function kindLabel(kind: string): string {
  switch (kind) {
    case "retest":
      return "延迟复测";
    case "mock":
      return "模拟面试";
    case "review":
      return "费曼复习";
    case "practice":
      return "专项实战";
    case "understand":
      return "概念拆解";
    case "goal":
      return "目标推进";
    default:
      return "备战任务";
  }
}

export default function StudyPlanCalendarBoard() {
  const resource = useRead<StudyPlanCalendar>("/learning/daily-plan/calendar");
  const action = useAction();

  const isMobile = useIsMobile();
  const [viewMode, setViewMode] = useState<"week" | "month">("week");
  const [selectedDayIso, setSelectedDayIso] = useState<string | null>(null);
  const [naturalOpen, setNaturalOpen] = useState(false);
  const [instruction, setInstruction] = useState("");
  const [overrideData, setOverrideData] = useState<StudyPlanCalendar | null>(null);
  const [notice, setNotice] = useState("");

  const calendar = overrideData ?? resource.data ?? null;

  const visibleDays = useMemo(() => {
    const days = calendar?.days ?? [];
    if (!days.length) return [];
    if (viewMode === "month") return days.slice(0, 35);
    const todayIndex = days.findIndex((day) => day.is_today);
    if (todayIndex < 0) return days.slice(0, 7);
    const weekStart = Math.max(0, todayIndex - days[todayIndex].weekday);
    return days.slice(weekStart, weekStart + 7);
  }, [calendar, viewMode]);

  function handleReschedule() {
    setNotice("");
    void action.run(async () => {
      await api.post("/learning/daily-plan/reschedule");
      setOverrideData(null);
      setNotice("已一键顺延逾期任务并重新均衡近期节奏。");
      resource.reload();
    });
  }

  function handleNaturalSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = instruction.trim();
    if (!trimmed) return;
    setNotice("");
    void action.run(async () => {
      const updated = await api.post<NaturalPlanResponse>("/learning/daily-plan/natural", {
        instruction: trimmed,
      });
      if (updated && Array.isArray(updated.days)) {
        setOverrideData(updated);
      }
      setInstruction("");
      setNaturalOpen(false);
      setNotice(
        `已按自然语言指令重排计划：距目标一面 ${updated?.days_remaining ?? calendar?.days_remaining ?? 0} 天，每日 ${updated?.daily_minutes ?? calendar?.daily_minutes ?? 60} 分钟。`,
      );
      resource.reload();
    });
  }

  const pct = Math.max(0, Math.min(100, calendar?.weekly_attainment_pct ?? 0));
  const activeMobileDay = useMemo(() => {
    if (!visibleDays.length) return null;
    if (selectedDayIso) {
      const hit = visibleDays.find((d) => d.date === selectedDayIso);
      if (hit) return hit;
    }
    return visibleDays.find((d) => d.is_today) ?? visibleDays[0];
  }, [visibleDays, selectedDayIso]);

  return (
    <section
      className="ial-panel cp-plan-board"
      aria-label="备战日程看板"
      data-testid="study-plan-calendar-board"
    >
      <PanelTitle
        icon="chart"
        title="备战学习计划 · 日程看板"
        detail={
          calendar
            ? `目标截止 ${calendar.deadline} · 每日 ${calendar.daily_minutes} 分钟`
            : "自动同步学习与评测打卡"
        }
      />

      <QueryState
        {...resource}
        retry={resource.reload}
        empty={
          resource.data && !calendar?.days?.length
            ? "暂无已排程的学习任务，点击下方「/plan 自然语言重排」即可生成。"
            : undefined
        }
      />

      {calendar && (
        <>
          <div className="cp-plan-kpi-bar">
            <div className="cp-plan-countdown" data-testid="plan-countdown">
              <span className="cp-plan-countdown-label">目标冲刺</span>
              <strong className="cp-tabular">{`距目标一面 ${calendar.days_remaining} 天`}</strong>
              {calendar.overdue_count ? (
                <span className="cp-plan-overdue-pill cp-tabular">
                  {`${calendar.overdue_count} 项待顺延`}
                </span>
              ) : null}
            </div>

            <div className="cp-plan-progress-block">
              <div className="cp-plan-progress-head">
                <span data-testid="plan-weekly-attainment">{`本周达成率 ${pct}%`}</span>
                <small className="cp-tabular">
                  {`总进度 ${calendar.completed_count} / ${calendar.total_count} 项`}
                </small>
              </div>
              <progress
                className="cp-plan-progress"
                value={pct}
                max={100}
                aria-label={`本周达成率 ${pct}%`}
              />
            </div>
          </div>

          {!!calendar.focus_domains?.length && (
            <div className="cp-pill-row cp-plan-focus-row" aria-label="当前聚焦能力域">
              <small className="ial-muted">当前聚焦：</small>
              {calendar.focus_domains.map((dom) => (
                <span key={dom} className="cp-stack-pill">
                  {dom}
                </span>
              ))}
            </div>
          )}

          <div className="cp-plan-toolbar">
            <div className="cp-plan-view-toggle" role="group" aria-label="视图切换">
              <button
                type="button"
                className={`cp-segment-tab${viewMode === "week" ? " is-active" : ""}`}
                aria-pressed={viewMode === "week"}
                data-testid="plan-view-week"
                onClick={() => setViewMode("week")}
              >
                周视图
              </button>
              <button
                type="button"
                className={`cp-segment-tab${viewMode === "month" ? " is-active" : ""}`}
                aria-pressed={viewMode === "month"}
                data-testid="plan-view-month"
                onClick={() => setViewMode("month")}
              >
                月视图
              </button>
            </div>

            <span className="ial-spacer" />

            <button
              type="button"
              className="ial-button"
              data-testid="plan-reschedule-btn"
              disabled={action.busy}
              onClick={handleReschedule}
            >
              ↻ 逾期一键顺延
            </button>
            <button
              type="button"
              className="ial-button ial-primary"
              data-testid="plan-natural-toggle"
              aria-expanded={naturalOpen}
              disabled={action.busy}
              onClick={() => setNaturalOpen((open) => !open)}
            >
              💬 /plan 自然语言重排
            </button>
          </div>

          {naturalOpen && (
            <form
              className="ial-inset cp-plan-natural-form"
              data-testid="plan-natural-form"
              onSubmit={handleNaturalSubmit}
            >
              <label>
                用一句话调整截止时间、每日时长与主攻方向
                <div className="cp-plan-natural-row">
                  <input
                    aria-label="自然语言重排指令"
                    data-testid="plan-natural-input"
                    placeholder="例如：3周后冲刺面试，每天90分钟，重点突破 RAG 和 Agent 评测"
                    maxLength={2000}
                    value={instruction}
                    onChange={(event) => setInstruction(event.target.value)}
                  />
                  <button
                    type="submit"
                    className="ial-button ial-primary"
                    data-testid="plan-natural-submit"
                    disabled={action.busy || !instruction.trim()}
                  >
                    {action.busy ? "重排中…" : "应用重排"}
                  </button>
                  <ButtonLink to={chatPromptLink("/plan ")}>去聊天页 /plan</ButtonLink>
                </div>
              </label>
            </form>
          )}

          <QueryState error={action.error} errorDetail={action.errorDetail} />
          {notice && (
            <p className="cp-status-toast" role="status" data-testid="plan-notice">
              {notice}
            </p>
          )}

          {isMobile && viewMode === "week" && visibleDays.length > 0 ? (
            <div className="cp-m-plan-week" data-testid="mobile-plan-week-strip">
              <div className="cp-m-week-strip" role="tablist" aria-label="本周备战日期选择">
                {visibleDays.map((day) => {
                  const active = activeMobileDay?.date === day.date;
                  const allDone =
                    day.items.length > 0 &&
                    day.items.every((item) => item.status === "completed" || Boolean(item.completed_on));
                  const hasOverdue = day.items.some(
                    (item) =>
                      item.status !== "completed" && !item.completed_on && day.date < calendar.today_iso,
                  );
                  const dotTone = allDone
                    ? "is-done"
                    : hasOverdue
                      ? "is-overdue"
                      : day.items.length > 0
                        ? "is-todo"
                        : "is-empty";
                  return (
                    <button
                      key={day.date}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      className={`cp-m-week-day${active ? " is-active" : ""}${day.is_today ? " is-today" : ""}`}
                      data-testid={`mobile-plan-day-chip-${day.date}`}
                      onClick={() => setSelectedDayIso(day.date)}
                    >
                      <small>{day.weekday_label.replace(/^周/, "")}</small>
                      <strong className="cp-tabular">{day.date.slice(8, 10).replace(/^0/, "")}</strong>
                      <span className={`cp-m-week-dot ${dotTone}`} aria-hidden="true" />
                    </button>
                  );
                })}
              </div>

              {activeMobileDay && (
                <div
                  className="cp-plan-day cp-m-selected-day"
                  data-testid={`plan-day-${activeMobileDay.date}`}
                >
                  <header className="cp-plan-day-head">
                    <div className="cp-plan-day-date">
                      <strong>{activeMobileDay.weekday_label}</strong>
                      <span className="cp-tabular">{shortDateLabel(activeMobileDay.date)}</span>
                      {activeMobileDay.is_today && <span className="cp-plan-today-pill">今日</span>}
                    </div>
                    <small className="cp-tabular">
                      {`${activeMobileDay.items.length} 项 · ${activeMobileDay.minutes}m`}
                    </small>
                  </header>

                  {activeMobileDay.items.length === 0 ? (
                    <p className="cp-plan-day-empty">缓冲 / 复盘日，暂无排程任务</p>
                  ) : (
                    <ul className="cp-plan-task-list">
                      {activeMobileDay.items.map((item) => {
                        const isDone = item.status === "completed" || Boolean(item.completed_on);
                        const isTodayTodo = activeMobileDay.is_today && !isDone;
                        const isOverdue = !isDone && activeMobileDay.date < calendar.today_iso;
                        const targetHref = item.action_url || chatLink("drill", item.title);
                        return (
                          <li
                            key={item.item_key}
                            className={`cp-plan-task-card${
                              isDone
                                ? " is-done"
                                : isTodayTodo
                                  ? " is-today-todo"
                                  : isOverdue
                                    ? " is-overdue"
                                    : " is-upcoming"
                            }`}
                          >
                            <Link to={targetHref} className="cp-plan-task-link">
                              <span className="cp-plan-task-status">
                                {isDone
                                  ? "✓ 自动核销"
                                  : isTodayTodo
                                    ? "▶ 今日待完成"
                                    : isOverdue
                                      ? "已逾期"
                                      : kindLabel(item.kind)}
                              </span>
                              <strong className="cp-plan-task-title">{item.title}</strong>
                              <span className="cp-plan-task-foot cp-tabular">
                                <span>{item.est_minutes} 分钟</span>
                                {isTodayTodo && <span className="cp-plan-start-cta">立即开练 →</span>}
                              </span>
                            </Link>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div
              className={`cp-plan-grid${viewMode === "month" ? " is-month" : ""}`}
              data-testid="plan-calendar-grid"
            >
            {visibleDays.map((day) => (
              <div
                key={day.date}
                className={`cp-plan-day${day.is_today ? " is-today" : ""}`}
                data-testid={`plan-day-${day.date}`}
              >
                <header className="cp-plan-day-head">
                  <div className="cp-plan-day-date">
                    <strong>{day.weekday_label}</strong>
                    <span className="cp-tabular">{shortDateLabel(day.date)}</span>
                    {day.is_today && <span className="cp-plan-today-pill">今日</span>}
                  </div>
                  <small className="cp-tabular">{day.minutes}m</small>
                </header>

                {day.items.length === 0 ? (
                  <p className="cp-plan-day-empty">缓冲 / 复盘日</p>
                ) : (
                  <ul className="cp-plan-task-list">
                    {day.items.map((item) => {
                      const isDone = item.status === "completed" || Boolean(item.completed_on);
                      const isTodayTodo = day.is_today && !isDone;
                      const isOverdue = !isDone && day.date < calendar.today_iso;
                      const targetHref = item.action_url || chatLink("drill", item.title);

                      return (
                        <li
                          key={item.item_key}
                          className={`cp-plan-task-card${
                            isDone
                              ? " is-done"
                              : isTodayTodo
                                ? " is-today-todo"
                                : isOverdue
                                  ? " is-overdue"
                                  : " is-upcoming"
                          }`}
                        >
                          <Link to={targetHref} className="cp-plan-task-link">
                            <span className="cp-plan-task-status">
                              {isDone
                                ? "✓ 自动核销"
                                : isTodayTodo
                                  ? "▶ 今日待完成"
                                  : isOverdue
                                    ? "已逾期"
                                    : kindLabel(item.kind)}
                            </span>
                            <strong className="cp-plan-task-title">{item.title}</strong>
                            <span className="cp-plan-task-foot cp-tabular">
                              <span>{item.est_minutes} 分钟</span>
                              {isTodayTodo && (
                                <span className="cp-plan-start-cta">立即开练 →</span>
                              )}
                            </span>
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            ))}
          </div>
          )}
        </>
      )}
    </section>
  );
}

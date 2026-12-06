import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type MutableRefObject,
} from "react";
import { Link } from "react-router-dom";
import { useLocale, useT } from "../../i18n";
import { Icon as KitIcon, type IconName } from "../kit/Icon";
import type { InspectorTab } from "./ContextInspector";
import {
  roles,
  workflows,
  type ActiveExamFocus,
  type Intent,
  type InterviewerPressure,
  type Role,
  type Workflow,
} from "./model";
import { HoldToTalkButton } from "../voice/HoldToTalkButton";

export type ComposerMode = "chat" | "practice" | "mock";

interface MockComposerMode {
  active: boolean;
  stageIndex: number;
  totalStages: number;
  stageName: string;
  draftSaved: boolean;
  submitLabel: string;
}

const HIGHER_MODAL_SELECTOR =
  'dialog[open], .cp-cmdk-dialog, .cp-dialog-panel, .ia-drawer, .modal-mask, .ia-inspector[aria-modal="true"], .cp-tc-drawer';

function hasHigherModal(): boolean {
  return (
    typeof document !== "undefined" &&
    typeof document.querySelector === "function" &&
    Boolean(document.querySelector(HIGHER_MODAL_SELECTOR))
  );
}

type PaletteAction = {
  key: string;
  run: () => void;
};

type PrimaryToolSpec = {
  id: "exam" | "mock" | "import";
  slash: string;
  icon: IconName;
  zhTitle: string;
  enTitle: string;
  zhDesc: string;
  enDesc: string;
};

const PRIMARY_TOOLS: readonly PrimaryToolSpec[] = [
  {
    id: "exam",
    slash: "exam",
    icon: "sparkles",
    zhTitle: "AI 实时出卷",
    enTitle: "AI Live Exam",
    zhDesc: "后台流式出题并逐题校验，不阻塞对话",
    enDesc: "Stream & validate questions in background",
  },
  {
    id: "mock",
    slash: "mock",
    icon: "target",
    zhTitle: "模拟面试",
    enTitle: "Mock Interview",
    zhDesc: "六阶段真实面试流程与逐轮追问",
    enDesc: "6-stage realistic interview walkthrough",
  },
  {
    id: "import",
    slash: "import",
    icon: "paperclip",
    zhTitle: "导入资料 / JD",
    enTitle: "Import Material / JD",
    zhDesc: "粘贴面经、项目笔记或目标岗位 JD",
    enDesc: "Paste notes, interview logs, or target JD",
  },
];

export default function Composer({
  input,
  put,
  role,
  selectRole,
  palette,
  togglePalette,
  start,
  open,
  status,
  send,
  disabled,
  running,
  interrupt,
  pressure = "realistic",
  onTogglePressure,
  onOpenMemory,
  onToggleExam,
  onStartMock,
  placeholderOverride,
  mockMode,
  activeExamFocus,
  onClearExamFocus,
  textareaRef,
}: {
  input: string;
  put: (text: string) => void;
  role: Role | null;
  selectRole: (role: Role | null) => void;
  palette: boolean;
  togglePalette: (open: boolean) => void;
  start: (id: Workflow) => void;
  open: (intent: Intent) => void;
  status?: string;
  send: () => void;
  disabled: boolean;
  running: boolean;
  interrupt: () => void;
  mode?: ComposerMode;
  onModeChange?: (mode: ComposerMode) => void;
  pressure?: InterviewerPressure;
  inspectorOpen?: boolean;
  inspectorTab?: InspectorTab;
  onTogglePressure?: () => void;
  onOpenMemory?: () => void;
  examActive?: boolean;
  onToggleExam?: () => void;
  onStartMock?: () => void;
  placeholderOverride?: string;
  mockMode?: MockComposerMode;
  activeExamFocus?: ActiveExamFocus | null;
  onClearExamFocus?: () => void;
  textareaRef?: MutableRefObject<HTMLTextAreaElement | null>;
}) {
  const t = useT();
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);

  const localTextarea = useRef<HTMLTextAreaElement | null>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const prevPaletteRef = useRef(palette);
  const [activeIndex, setActiveIndex] = useState(0);
  const [navigated, setNavigated] = useState(false);

  const slash = /^\/([a-z]*)$/i.exec(input.trim());
  const query = slash?.[1].toLowerCase() ?? "";
  const shown = palette || !!slash;

  const visibleTools = useMemo(
    () =>
      query
        ? PRIMARY_TOOLS.filter((item) => item.slash.startsWith(query))
        : [...PRIMARY_TOOLS],
    [query],
  );
  const matchingRoles = useMemo(
    () => (query ? roles.filter((item) => item.id.startsWith(query)) : []),
    [query],
  );
  const visibleWorkflows = useMemo(
    () =>
      query
        ? workflows.filter((item) => (item.id as string) !== "mock" && item.id.startsWith(query))
        : [],
    [query],
  );
  const selected = roles.find((item) => item.id === role);

  const slashRef = useRef(slash);
  slashRef.current = slash;
  const putRef = useRef(put);
  putRef.current = put;
  const togglePaletteRef = useRef(togglePalette);
  togglePaletteRef.current = togglePalette;

  const MAX_COMPOSER_HEIGHT = 200;

  useLayoutEffect(() => {
    const syncHeight = () => {
      const el = localTextarea.current;
      if (!el || !el.style) return;
      el.style.height = "auto";
      const scrollHeight = el.scrollHeight;
      if (typeof scrollHeight === "number" && scrollHeight > 0) {
        const computedStyle =
          typeof window !== "undefined" && typeof window.getComputedStyle === "function"
            ? window.getComputedStyle(el)
            : null;
        const parsedLine = computedStyle ? parseFloat(computedStyle.lineHeight) : NaN;
        const parsedPadTop = computedStyle ? parseFloat(computedStyle.paddingTop) : NaN;
        const parsedPadBottom = computedStyle ? parseFloat(computedStyle.paddingBottom) : NaN;
        const lineHeight = Number.isFinite(parsedLine) && parsedLine > 0 ? parsedLine : 22;
        const padY =
          (Number.isFinite(parsedPadTop) ? parsedPadTop : 4) +
          (Number.isFinite(parsedPadBottom) ? parsedPadBottom : 4);
        const maxHeight = Math.min(MAX_COMPOSER_HEIGHT, Math.round(lineHeight * 8 + padY));
        const clamped = Math.min(scrollHeight, maxHeight);
        el.style.height = `${clamped}px`;
        el.style.overflowY = scrollHeight > maxHeight ? "auto" : "hidden";
      } else {
        el.style.height = "";
        el.style.overflowY = "hidden";
      }
    };
    syncHeight();
    if (typeof window === "undefined" || typeof window.addEventListener !== "function") return;
    window.addEventListener("resize", syncHeight);
    return () => window.removeEventListener?.("resize", syncHeight);
  }, [input]);

  useEffect(() => {
    setActiveIndex(0);
    setNavigated(false);
  }, [shown, query]);

  useEffect(() => {
    if (palette && !prevPaletteRef.current) {
      localTextarea.current?.focus?.();
    }
    prevPaletteRef.current = palette;
  }, [palette]);

  useEffect(() => {
    if (
      !shown ||
      typeof window === "undefined" ||
      typeof window.addEventListener !== "function"
    ) {
      return;
    }
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
      if (hasHigherModal()) return;
      if (event.key !== "Escape") return;
      event.preventDefault?.();
      if (slashRef.current) putRef.current("");
      togglePaletteRef.current(false);
      localTextarea.current?.focus?.();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener?.("keydown", onKeyDown);
  }, [shown]);

  function focusTextarea() {
    localTextarea.current?.focus?.();
  }

  function closePopover() {
    if (slash) put("");
    togglePalette(false);
  }

  function runTool(id: PrimaryToolSpec["id"]) {
    closePopover();
    if (id === "exam") {
      if (onToggleExam) onToggleExam();
      else open("exam");
      return;
    }
    if (id === "mock") {
      if (onStartMock) onStartMock();
      else start("mock");
      return;
    }
    open("import");
  }

  function pickRole(id: Role) {
    selectRole(id);
    closePopover();
    if (id === "exam") open("exam");
    focusTextarea();
  }

  function runWorkflow(id: Workflow) {
    closePopover();
    start(id);
  }

  const secondaryIntents: readonly { intent: Intent; zh: string; en: string }[] = [
    { intent: "jd", zh: "对标 JD", en: "Match JD" },
    { intent: "plan", zh: "学习计划", en: "Study plan" },
    { intent: "questions", zh: "搜题练题", en: "Search questions" },
  ];

  const paletteActions: PaletteAction[] = [
    ...visibleTools.map((tool) => ({
      key: `tool:${tool.id}`,
      run: () => runTool(tool.id),
    })),
    ...matchingRoles.map((item) => ({
      key: `role:${item.id}`,
      run: () => pickRole(item.id),
    })),
    ...visibleWorkflows.map((item) => ({
      key: `workflow:${item.id}`,
      run: () => runWorkflow(item.id),
    })),
    ...(!query
      ? secondaryIntents.map((item) => ({
          key: `intent:${item.intent}`,
          run: () => {
            closePopover();
            open(item.intent);
          },
        }))
      : []),
  ];

  const safeIndex =
    paletteActions.length > 0 ? Math.min(activeIndex, paletteActions.length - 1) : 0;

  optionRefs.current.length = paletteActions.length;

  useEffect(() => {
    if (shown && navigated) {
      optionRefs.current[safeIndex]?.scrollIntoView?.({ block: "nearest" });
    }
  }, [shown, navigated, safeIndex]);

  function inputKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.keyCode === 229 ||
      event.nativeEvent?.isComposing ||
      event.nativeEvent?.keyCode === 229
    ) {
      return;
    }

    if (shown && paletteActions.length > 0) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setNavigated(true);
        setActiveIndex((idx) => (idx + 1) % paletteActions.length);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        setNavigated(true);
        setActiveIndex((idx) => (idx - 1 + paletteActions.length) % paletteActions.length);
        return;
      }
    }

    if (event.key === "Escape" && shown) {
      event.preventDefault();
      closePopover();
      return;
    }

    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    if (disabled || running) return;

    if (shown && paletteActions.length > 0 && (slash || navigated || !input.trim())) {
      paletteActions[safeIndex]?.run();
      return;
    }
    if (!slash || !paletteActions.length) {
      send();
    }
  }

  const pressureLabel =
    pressure === "gentle"
      ? label("压力 · 温和", "Pressure · Gentle")
      : pressure === "stress"
        ? label("压力 · 压力", "Pressure · Stress")
        : label("压力 · 真实", "Pressure · Realistic");

  let cursor = 0;

  return (
    <footer className="ia-chat-composer ia-chat-composer--minimal">
      {shown && (
        <section
          className="ia-chat-palette ia-minimal-popover"
          aria-label={label("快捷工具与斜杠命令", "Tools & slash commands")}
          data-testid="composer-trigger-popover"
        >
          <header className="ia-chat-card-head">
            <h3>{label("发起工具或命令", "Tools & commands")}</h3>
            <button
              type="button"
              onClick={closePopover}
              aria-label={t("interview.palette.close")}
            >
              ×
            </button>
          </header>

          <div
            className="ia-chat-palette-options"
            role="listbox"
            aria-label={label("工具列表", "Tool options")}
          >
            <div className="ia-minimal-tool-list">
              {visibleTools.map((tool) => {
                const idx = cursor++;
                const isHighlighted = idx === safeIndex;
                return (
                  <button
                    ref={(el) => {
                      optionRefs.current[idx] = el;
                    }}
                    key={tool.id}
                    type="button"
                    role="option"
                    aria-selected={isHighlighted}
                    className={`ia-minimal-tool-item${isHighlighted ? " is-active" : ""}`}
                    data-testid={`composer-tool-${tool.id}`}
                    disabled={disabled || running}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => runTool(tool.id)}
                  >
                    <span className="ia-minimal-tool-icon" aria-hidden="true">
                      <KitIcon name={tool.icon} size={15} />
                    </span>
                    <span className="ia-minimal-tool-copy">
                      <strong>{label(tool.zhTitle, tool.enTitle)}</strong>
                      <small>{label(tool.zhDesc, tool.enDesc)}</small>
                    </span>
                    <code>/{tool.slash}</code>
                  </button>
                );
              })}

              {matchingRoles.map((item) => {
                const idx = cursor++;
                const isHighlighted = idx === safeIndex;
                return (
                  <button
                    ref={(el) => {
                      optionRefs.current[idx] = el;
                    }}
                    key={item.id}
                    type="button"
                    role="option"
                    aria-selected={isHighlighted}
                    className={`ia-minimal-tool-item${isHighlighted ? " is-active" : ""}`}
                    disabled={disabled || running}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => pickRole(item.id)}
                  >
                    <span className="ia-minimal-tool-icon" aria-hidden="true">
                      <KitIcon name="user" size={14} />
                    </span>
                    <span className="ia-minimal-tool-copy">
                      <strong>{t("interview.role." + item.id)}</strong>
                      <small>{t("interview.role." + item.id + ".detail")}</small>
                    </span>
                    <code>/{item.id}</code>
                  </button>
                );
              })}

              {visibleWorkflows.map((item) => {
                const idx = cursor++;
                const isHighlighted = idx === safeIndex;
                return (
                  <button
                    ref={(el) => {
                      optionRefs.current[idx] = el;
                    }}
                    key={item.id}
                    type="button"
                    role="option"
                    aria-selected={isHighlighted}
                    className={`ia-minimal-tool-item${isHighlighted ? " is-active" : ""}`}
                    disabled={disabled || running}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => runWorkflow(item.id)}
                  >
                    <span className="ia-minimal-tool-icon" aria-hidden="true">
                      <KitIcon name="play" size={14} />
                    </span>
                    <span className="ia-minimal-tool-copy">
                      <strong>{t("interview.workflow." + item.id)}</strong>
                    </span>
                    <code>/{item.id}</code>
                  </button>
                );
              })}

              {visibleTools.length === 0 &&
                matchingRoles.length === 0 &&
                visibleWorkflows.length === 0 && (
                  <p className="ia-minimal-tool-empty">{t("interview.roles.empty")}</p>
                )}
            </div>

            {!query && (
              <div className="ia-minimal-secondary-row">
                {secondaryIntents.map((item) => {
                  const idx = cursor++;
                  const isHighlighted = idx === safeIndex;
                  return (
                    <button
                      ref={(el) => {
                        optionRefs.current[idx] = el;
                      }}
                      key={item.intent}
                      type="button"
                      role="option"
                      aria-selected={isHighlighted}
                      className={`ia-minimal-chip${isHighlighted ? " is-active" : ""}`}
                      disabled={disabled || running}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => {
                        closePopover();
                        open(item.intent);
                      }}
                    >
                      {label(item.zh, item.en)}
                    </button>
                  );
                })}
                {onTogglePressure && (
                  <button
                    type="button"
                    className="ia-minimal-chip"
                    onClick={() => {
                      closePopover();
                      onTogglePressure();
                    }}
                  >
                    <KitIcon name="sliders" size={12} />
                    <span>{pressureLabel}</span>
                  </button>
                )}
                {onOpenMemory && (
                  <button
                    type="button"
                    className="ia-minimal-chip"
                    onClick={() => {
                      closePopover();
                      onOpenMemory();
                    }}
                  >
                    <KitIcon name="memory" size={12} />
                    <span>{label("会话记忆", "Memory")}</span>
                  </button>
                )}
                <Link
                  to="/library/podcasts"
                  className="ia-minimal-chip"
                  onClick={closePopover}
                >
                  <KitIcon name="headphones" size={12} />
                  <span>{label("通勤播客", "Podcast")}</span>
                </Link>
              </div>
            )}
          </div>
        </section>
      )}

      <form
        data-tour-id="composer"
        className={
          mockMode?.active ? "ia-chat-composer-box is-mock-answer" : "ia-chat-composer-box"
        }
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        {activeExamFocus && !mockMode?.active && (
          <div className="ia-composer-exam-pill" data-testid="composer-exam-focus-pill" role="status">
            <span className="ia-composer-exam-pill-copy">
              <KitIcon name="target" size={13} />
              <strong>
                {activeExamFocus.orderNo
                  ? label(
                      `当前聚焦：考试 #${activeExamFocus.examId} · 第 ${activeExamFocus.orderNo} 题`,
                      `Focused: Exam #${activeExamFocus.examId} · Q#${activeExamFocus.orderNo}`,
                    )
                  : label(
                      `当前绑定：考试 #${activeExamFocus.examId} · 整场复盘`,
                      `Bound: Exam #${activeExamFocus.examId} · Full review`,
                    )}
              </strong>
              {activeExamFocus.questionTitle && (
                <span className="ia-composer-exam-pill-title">
                  {activeExamFocus.questionTitle}
                </span>
              )}
              {activeExamFocus.rubricCriterion && (
                <span className="ia-composer-exam-pill-rubric">
                  {label("评分项：", "Rubric: ")}
                  {activeExamFocus.rubricCriterion}
                </span>
              )}
            </span>
            {onClearExamFocus && (
              <button
                type="button"
                className="ia-composer-exam-pill-clear"
                onClick={onClearExamFocus}
                aria-label={
                  activeExamFocus.orderNo
                    ? label("切回整场考试复盘", "Switch back to whole exam")
                    : label("解除考试聚焦", "Clear exam focus")
                }
              >
                ×
              </button>
            )}
          </div>
        )}

        {mockMode?.active ? (
          <div className="ia-composer-mock-strip" role="status">
            <span className="ia-composer-mock-title">
              <KitIcon name="target" size={14} />
              <strong>
                {label(
                  `模拟面试作答 · 第 ${mockMode.stageIndex + 1}/${mockMode.totalStages} 步 · ${mockMode.stageName}`,
                  `Mock interview answer · Step ${mockMode.stageIndex + 1}/${mockMode.totalStages} · ${mockMode.stageName}`,
                )}
              </strong>
            </span>
            <small className="ia-composer-mock-draft">
              {mockMode.draftSaved
                ? label("草稿已自动保存", "Draft autosaved")
                : label("草稿保存在本机", "Draft saved locally")}
            </small>
          </div>
        ) : selected ? (
          <div className="ia-composer-topbar">
            <div className="ia-chat-selected">
              <span>{t("interview.role." + selected.id)}</span>
              <button
                type="button"
                onClick={() => selectRole(null)}
                aria-label={t("interview.role.reset")}
              >
                ×
              </button>
            </div>
          </div>
        ) : null}

        <textarea
          ref={(el) => {
            localTextarea.current = el;
            if (textareaRef) textareaRef.current = el;
          }}
          className="ia-composer-input"
          rows={1}
          aria-label={t("interview.composer.input")}
          disabled={disabled}
          value={input}
          maxLength={8000}
          onKeyDown={inputKey}
          onChange={(event) => put(event.target.value)}
          placeholder={
            placeholderOverride ||
            (mockMode?.active
              ? label(
                  "写下你对当前面试问题的回答，完成后点击右侧提交回答…",
                  "Write your answer to the current interview question, then submit…",
                )
              : label(
                  "输入你想聊的面试问题，或输入 / 调出出卷与模拟面试…",
                  "Ask an interview question, or type / for Live Exam & Mock Interview…",
                ))
          }
        />

        <div className="ia-chat-actions ia-chat-composer-actions ia-composer-minimal-bar">
          <div className="ia-composer-minimal-left" data-tour-id="composer-pills">
            <button
              type="button"
              className={`ia-composer-plus-btn${shown ? " is-active" : ""}`}
              data-testid="composer-plus-trigger"
              aria-expanded={shown}
              aria-label={label("打开工具与命令", "Open tools & commands")}
              title={label("工具与命令（也可输入 /）", "Tools & commands (or type /)")}
              onClick={() => {
                const nextShown = !shown;
                if (shown && slash) put("");
                togglePalette(nextShown);
                if (nextShown) focusTextarea();
              }}
            >
              <KitIcon name="plus" size={16} />
            </button>
            {status && <span role="status">{status}</span>}
          </div>

          <div className="ia-composer-minimal-right">
            <HoldToTalkButton
              english={english}
              disabled={disabled || running}
              variant="bar"
              enableHotkey
              testId="composer-voice-btn"
              onTranscript={(spoken) => {
                const el = localTextarea.current;
                const current = input;
                if (
                  el &&
                  typeof el.selectionStart === "number" &&
                  typeof el.selectionEnd === "number"
                ) {
                  const startPos = el.selectionStart;
                  const endPos = el.selectionEnd;
                  const before = current.slice(0, startPos);
                  const after = current.slice(endPos);
                  const padLeft = before && !/\s$/.test(before) ? " " : "";
                  const next = (before + padLeft + spoken + after).slice(0, 8000);
                  put(next);
                  requestAnimationFrame(() => {
                    const pos = Math.min(next.length, before.length + padLeft.length + spoken.length);
                    el.focus?.();
                    el.setSelectionRange?.(pos, pos);
                  });
                } else {
                  const sep = current && !/\s$/.test(current) ? " " : "";
                  put((current + sep + spoken).slice(0, 8000));
                }
              }}
            />

            {running ? (
              <button
                type="button"
                className="ia-chat-primary ia-chat-send"
                onClick={interrupt}
                disabled={disabled}
              >
                {t("interview.stop")}
              </button>
            ) : mockMode?.active ? (
              <button
                className="ia-chat-primary ia-chat-send ia-chat-send-label"
                type="submit"
                disabled={!input.trim() || disabled}
              >
                <span>{mockMode.submitLabel}</span>
                <KitIcon name="send" size={14} />
              </button>
            ) : (
              <button
                className="ia-chat-primary ia-chat-send"
                type="submit"
                aria-label={t("interview.send")}
                disabled={!input.trim() || disabled}
              >
                <KitIcon name="arrow-up" size={16} />
              </button>
            )}
          </div>
        </div>
      </form>
    </footer>
  );
}

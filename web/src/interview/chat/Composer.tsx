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
import { Icon as KitIcon } from "../kit/Icon";
import { LiquidSegmented } from "../kit/TactileControls";
import type { InspectorTab } from "./ContextInspector";
import {
  roles,
  workflows,
  type Intent,
  type InterviewerPressure,
  type Role,
  type Workflow,
} from "./model";

export type ComposerMode = "chat" | "practice" | "mock";

interface MockComposerMode {
  active: boolean;
  stageIndex: number;
  totalStages: number;
  stageName: string;
  draftSaved: boolean;
  submitLabel: string;
}

const shortcuts: Intent[] = ["exam", "plan", "quiz", "benchmark", "questions", "jd"];

const HIGHER_MODAL_SELECTOR =
  'dialog[open], .cp-cmdk-dialog, .cp-dialog-panel, .ia-drawer, .modal-mask, .ia-inspector[aria-modal="true"]';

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
  mode = "chat",
  onModeChange,
  pressure = "realistic",
  inspectorOpen = false,
  inspectorTab,
  onTogglePressure,
  examActive = false,
  onToggleExam,
  mockMode,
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
  examActive?: boolean;
  onToggleExam?: () => void;
  mockMode?: MockComposerMode;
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
  const [podcastOpen, setPodcastOpen] = useState(false);

  const slash = /^\/([a-z]*)$/i.exec(input.trim());
  const query = slash?.[1].toLowerCase() ?? "";
  const shown = palette || !!slash;
  const matching = useMemo(() => roles.filter((item) => item.id.startsWith(query)), [query]);
  const visibleWorkflows = useMemo(
    () => (query ? workflows.filter((item) => item.id.startsWith(query)) : [...workflows]),
    [query],
  );
  const visibleShortcuts = useMemo(() => (query ? [] : shortcuts), [query]);
  const selected = roles.find((item) => item.id === role);

  const slashRef = useRef(slash);
  slashRef.current = slash;
  const putRef = useRef(put);
  putRef.current = put;
  const togglePaletteRef = useRef(togglePalette);
  togglePaletteRef.current = togglePalette;

  const lineCount = Math.min(8, Math.max(1, input.split("\n").length));

  useLayoutEffect(() => {
    const el = localTextarea.current;
    if (!el || !el.style) return;
    el.style.height = "auto";
    const scrollHeight = el.scrollHeight;
    if (typeof scrollHeight === "number" && scrollHeight > 0) {
      const computed =
        typeof window !== "undefined" && typeof window.getComputedStyle === "function"
          ? parseFloat(window.getComputedStyle(el).lineHeight)
          : NaN;
      const lineHeight = Number.isFinite(computed) && computed > 0 ? computed : 22;
      const maxHeight = Math.round(lineHeight * 8 + 12);
      el.style.height = `${Math.min(scrollHeight, maxHeight)}px`;
    } else {
      el.style.height = "";
    }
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
      (!shown && !podcastOpen) ||
      typeof window === "undefined" ||
      typeof window.addEventListener !== "function"
    ) {
      return;
    }
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
      if (hasHigherModal()) return;
      if (event.key !== "Escape") return;
      if (podcastOpen) {
        event.preventDefault?.();
        setPodcastOpen(false);
        return;
      }
      if (shown) {
        event.preventDefault?.();
        if (slashRef.current) putRef.current("");
        togglePaletteRef.current(false);
        localTextarea.current?.focus?.();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener?.("keydown", onKeyDown);
  }, [shown, podcastOpen]);

  function focusTextarea() {
    localTextarea.current?.focus?.();
  }

  function pick(id: Role) {
    selectRole(id);
    if (slash) put("");
    togglePalette(false);
    if (id === "exam") open("exam");
    focusTextarea();
  }

  function runWorkflow(id: Workflow) {
    if (slash) put("");
    togglePalette(false);
    start(id);
  }

  function runShortcut(intent: Intent) {
    if (slash) put("");
    togglePalette(false);
    open(intent);
  }

  const paletteActions: PaletteAction[] = [
    ...matching.map((item) => ({
      key: `role:${item.id}`,
      run: () => pick(item.id),
    })),
    ...visibleWorkflows.map((item) => ({
      key: `workflow:${item.id}`,
      run: () => runWorkflow(item.id),
    })),
    ...visibleShortcuts.map((intent) => ({
      key: `shortcut:${intent}`,
      run: () => runShortcut(intent),
    })),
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
    )
      return;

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

    if (event.key === "Escape") {
      if (podcastOpen) {
        event.preventDefault();
        setPodcastOpen(false);
        return;
      }
      if (shown) {
        event.preventDefault();
        if (slash) put("");
        togglePalette(false);
        return;
      }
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

  const modeOptions: readonly { value: ComposerMode; label: string }[] = [
    { value: "chat", label: label("自由对话", "Ask") },
    { value: "practice", label: label("出题演练", "Practice") },
    { value: "mock", label: label("模拟面试", "Mock") },
  ];

  const pressureLabel =
    pressure === "gentle"
      ? label("压力 · 温和", "Pressure · Gentle")
      : pressure === "stress"
        ? label("压力 · 压力", "Pressure · Stress")
        : label("压力 · 真实", "Pressure · Realistic");

  let cursor = 0;

  return (
    <footer className="ia-chat-composer">
      {shown && (
        <section className="ia-chat-palette" aria-label={t("interview.palette")}>
          <header className="ia-chat-card-head">
            <h3>{t("interview.palette")}</h3>
            <button
              type="button"
              onClick={() => {
                if (slash) put("");
                togglePalette(false);
              }}
              aria-label={t("interview.palette.close")}
            >
              ×
            </button>
          </header>
          <div
            className="ia-chat-palette-options"
            role="listbox"
            aria-label={t("interview.palette")}
          >
            <div className="ia-chat-palette-grid">
              <div>
                <h4>{t("interview.roles")}</h4>
                {matching.map((item) => {
                  const idx = cursor++;
                  const isHighlighted = idx === safeIndex;
                  return (
                    <button
                      ref={(el) => {
                        optionRefs.current[idx] = el;
                      }}
                      type="button"
                      role="option"
                      aria-selected={isHighlighted}
                      className={`ia-chat-palette-entry${isHighlighted ? " is-active" : ""}`}
                      key={item.id}
                      disabled={disabled || running}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => pick(item.id)}
                    >
                      <strong>{t("interview.role." + item.id)}</strong>
                      <code>/{item.id}</code>
                      <small>{t("interview.role." + item.id + ".detail")}</small>
                    </button>
                  );
                })}
                {!matching.length && <p>{t("interview.roles.empty")}</p>}
              </div>
              {visibleWorkflows.length > 0 && (
                <div>
                  <h4>{t("interview.skills")}</h4>
                  {visibleWorkflows.map((item) => {
                    const idx = cursor++;
                    const isHighlighted = idx === safeIndex;
                    return (
                      <button
                        ref={(el) => {
                          optionRefs.current[idx] = el;
                        }}
                        type="button"
                        role="option"
                        aria-selected={isHighlighted}
                        className={`ia-chat-palette-entry${isHighlighted ? " is-active" : ""}`}
                        key={item.id}
                        disabled={disabled || running}
                        onMouseEnter={() => setActiveIndex(idx)}
                        onClick={() => runWorkflow(item.id)}
                      >
                        <strong>{t("interview.workflow." + item.id)}</strong>
                        <KitIcon name="chevron-right" size={14} />
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
            {visibleShortcuts.length > 0 && (
              <div className="ia-chat-actions ia-chat-shortcuts">
                {visibleShortcuts.map((intent) => {
                  const idx = cursor++;
                  const isHighlighted = idx === safeIndex;
                  return (
                    <button
                      ref={(el) => {
                        optionRefs.current[idx] = el;
                      }}
                      type="button"
                      role="option"
                      aria-selected={isHighlighted}
                      className={isHighlighted ? "is-active" : undefined}
                      key={intent}
                      disabled={disabled || running}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => runShortcut(intent)}
                    >
                      {t("interview.shortcut." + intent)}
                    </button>
                  );
                })}
                <Link to="/library/questions">{t("interview.library")}</Link>
              </div>
            )}
          </div>
        </section>
      )}

      {podcastOpen && (
        <section
          className="ia-podcast-popover"
          aria-label={label("通勤播客快捷入口", "Commute podcast quick access")}
        >
          <header className="ia-podcast-popover-head">
            <span className="ia-podcast-popover-title">
              <KitIcon name="headphones" size={15} />
              <strong>{label("通勤播客", "Commute podcast")}</strong>
            </span>
            <button
              type="button"
              className="ia-podcast-popover-close"
              aria-label={label("关闭播客弹层", "Close podcast popover")}
              onClick={() => setPodcastOpen(false)}
            >
              <KitIcon name="close" size={14} />
            </button>
          </header>
          <p>
            {label(
              "碎片时间收听结构化复盘音频，不占用当前对话画布。",
              "Listen to structured review audio on the go without cluttering chat.",
            )}
          </p>
          <div className="ia-podcast-popover-actions">
            <Link to="/library/podcasts" onClick={() => setPodcastOpen(false)}>
              <KitIcon name="audio" size={14} />
              <span>{label("打开通勤播客库", "Open podcast library")}</span>
            </Link>
          </div>
        </section>
      )}

      <form
        className={
          mockMode?.active ? "ia-chat-composer-box is-mock-answer" : "ia-chat-composer-box"
        }
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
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
        ) : (
          <div className="ia-composer-topbar">
            {onModeChange && (
              <LiquidSegmented<ComposerMode>
                value={mode}
                options={modeOptions}
                onChange={onModeChange}
                ariaLabel={label("对话模式", "Conversation mode")}
                size="sm"
              />
            )}
            {selected && (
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
            )}
          </div>
        )}

        <textarea
          ref={(el) => {
            localTextarea.current = el;
            if (textareaRef) textareaRef.current = el;
          }}
          rows={lineCount}
          aria-label={t("interview.composer.input")}
          disabled={disabled}
          value={input}
          maxLength={8000}
          onKeyDown={inputKey}
          onChange={(event) => put(event.target.value)}
          placeholder={
            mockMode?.active
              ? label(
                  "写下你对当前面试问题的回答，完成后点击右侧提交回答…",
                  "Write your answer to the current interview question, then submit…",
                )
              : t("interview.composer.placeholder")
          }
        />

        <div className="ia-chat-actions ia-chat-composer-actions">
          <button type="button" onClick={() => open("import")}>
            <KitIcon name="paperclip" size={14} />
            {t("interview.attachment")}
          </button>
          <button
            type="button"
            aria-expanded={shown}
            aria-label={t("interview.palette.open")}
            onClick={() => {
              const nextShown = !shown;
              if (shown && slash) put("");
              togglePalette(nextShown);
              if (nextShown) focusTextarea();
            }}
          >
            <KitIcon name="sliders" size={14} />
            {t("interview.palette")}
          </button>

          <div className="ia-summon-row">
            <button
              type="button"
              className={`ia-summon-pill${inspectorOpen && inspectorTab === "pressure" ? " is-active" : ""}`}
              data-summon="pressure"
              aria-pressed={Boolean(inspectorOpen && inspectorTab === "pressure")}
              onClick={() => onTogglePressure?.()}
            >
              <KitIcon name="sliders" size={13} />
              <span>{pressureLabel}</span>
            </button>
            <button
              type="button"
              className={`ia-summon-pill${examActive ? " is-active" : ""}`}
              data-summon="exam"
              aria-pressed={Boolean(examActive)}
              onClick={() => (onToggleExam ? onToggleExam() : open("exam"))}
            >
              <KitIcon name="clipboard" size={13} />
              <span>{label("面试官出卷", "Exam builder")}</span>
            </button>
            <button
              type="button"
              className={`ia-summon-pill${podcastOpen ? " is-active" : ""}`}
              data-summon="podcast"
              aria-expanded={podcastOpen}
              onClick={() => setPodcastOpen((openNow) => !openNow)}
            >
              <KitIcon name="headphones" size={13} />
              <span>{label("播客", "Podcast")}</span>
            </button>
          </div>

          {status && <span role="status">{status}</span>}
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
      </form>
      <small>{t("interview.composer.help")}</small>
    </footer>
  );
}

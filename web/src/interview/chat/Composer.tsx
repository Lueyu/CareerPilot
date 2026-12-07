import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
  type KeyboardEvent,
  type MutableRefObject,
} from "react";
import {
  BookOpen,
  Briefcase,
  ClipboardCheck,
  FileText,
  FolderGit2,
  Image as ImageIcon,
  Link2,
  Pin,
  Sparkles,
  X,
} from "lucide-react";
import { useLocale, useT } from "../../i18n";
import { Icon as KitIcon } from "../kit/Icon";
import { HoldToTalkButton } from "../voice/HoldToTalkButton";
import { AddContextPopover } from "./AddContextPopover";
import {
  BUILTIN_SKILLS,
  getDefaultSkillParams,
  type BuiltinSkillSpec,
} from "./builtinSkills";
import type { InspectorTab } from "./ContextInspector";
import { ModelPickerButton } from "./ModelPickerButton";
import {
  roles,
  type ActiveExamFocus,
  type ContextAttachment,
  type Intent,
  type InterviewerPressure,
  type ModelOption,
  type Role,
  type Workflow,
} from "./model";
import { SkillIcon, SkillLauncherPopover } from "./SkillLauncherPopover";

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

function isImageFile(file: File): boolean {
  return /^image\//i.test(file.type) || /\.(png|jpe?g|webp|gif)$/i.test(file.name);
}

function renderContextIcon(kind: ContextAttachment["kind"]) {
  switch (kind) {
    case "url":
      return <Link2 size={12} aria-hidden="true" />;
    case "question":
      return <Sparkles size={12} aria-hidden="true" />;
    case "project":
      return <FolderGit2 size={12} aria-hidden="true" />;
    case "exam":
      return <ClipboardCheck size={12} aria-hidden="true" />;
    case "jd":
      return <Briefcase size={12} aria-hidden="true" />;
    case "note":
      return <BookOpen size={12} aria-hidden="true" />;
    default:
      return <FileText size={12} aria-hidden="true" />;
  }
}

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
  onToggleExam,
  onStartMock,
  placeholderOverride,
  mockMode,
  activeExamFocus,
  onClearExamFocus,
  textareaRef,
  attachments = [],
  onAddFiles,
  onRemoveFile,
  fileInputRef,
  activeSkill: controlledSkill,
  skillParams: controlledSkillParams,
  onSelectSkill,
  onClearSkill,
  onChangeSkillParam,
  contextAttachments = [],
  onAddContext,
  onRemoveContext,
  onTogglePinContext,
  selectedModel: controlledModel,
  onSelectModel,
  sessionId,
  sessionModelId,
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
  attachments?: File[];
  onAddFiles?: (files: File[]) => void;
  onRemoveFile?: (index: number) => void;
  fileInputRef?: MutableRefObject<HTMLInputElement | null>;
  activeSkill?: BuiltinSkillSpec | null;
  skillParams?: Record<string, string>;
  onSelectSkill?: (skill: BuiltinSkillSpec) => void;
  onClearSkill?: () => void;
  onChangeSkillParam?: (key: string, value: string) => void;
  contextAttachments?: ContextAttachment[];
  onAddContext?: (item: ContextAttachment) => void;
  onRemoveContext?: (id: string) => void;
  onTogglePinContext?: (id: string) => void;
  selectedModel?: ModelOption | null;
  onSelectModel?: (model: ModelOption | null) => void;
  sessionId?: number;
  sessionModelId?: string | null;
}) {
  const t = useT();
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);

  const localTextarea = useRef<HTMLTextAreaElement | null>(null);
  const localFileInput = useRef<HTMLInputElement | null>(null);
  const skillPopoverRef = useRef<HTMLElement>(null);
  const skillsTriggerRef = useRef<HTMLButtonElement>(null);
  const addContextPopoverRef = useRef<HTMLElement>(null);
  const plusTriggerRef = useRef<HTMLButtonElement>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const prevPaletteRef = useRef(palette);

  const [activeIndex, setActiveIndex] = useState(0);
  const [navigated, setNavigated] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [addContextOpen, setAddContextOpen] = useState(false);
  const [slashDismissed, setSlashDismissed] = useState(false);
  const [atDismissed, setAtDismissed] = useState(false);
  const [localSkill, setLocalSkill] = useState<BuiltinSkillSpec | null>(null);
  const [localSkillParams, setLocalSkillParams] = useState<Record<string, string>>({});
  const [localModel, setLocalModel] = useState<ModelOption | null>(null);
  const [pinnedFileKeys, setPinnedFileKeys] = useState<Set<string>>(() => new Set());

  const activeSkill = controlledSkill !== undefined ? controlledSkill : localSkill;
  const skillParams = controlledSkillParams !== undefined ? controlledSkillParams : localSkillParams;
  const selectedModel = controlledModel !== undefined ? controlledModel : localModel;
  const handleModelSelect = onSelectModel ?? setLocalModel;

  const hasImageAttachment = useMemo(
    () =>
      attachments.some(isImageFile) ||
      contextAttachments.some((c) => c.kind === "file" && c.isImage),
    [attachments, contextAttachments],
  );

  const hasSendableContent =
    Boolean(input.trim()) ||
    attachments.length > 0 ||
    contextAttachments.length > 0 ||
    Boolean(activeSkill);

  function triggerFilePicker(accept?: string) {
    const el = fileInputRef?.current ?? localFileInput.current;
    if (!el) return;
    if (accept) {
      el.accept = accept;
    }
    el.click?.();
  }

  function handlePaste(event: ClipboardEvent<HTMLTextAreaElement>) {
    if (!onAddFiles || disabled || running) return;
    const items = event.clipboardData?.items;
    if (!items?.length) return;
    const pastedFiles: File[] = [];
    for (let i = 0; i < items.length; i += 1) {
      const it = items[i];
      if (it.kind === "file") {
        const f = it.getAsFile();
        if (f) pastedFiles.push(f);
      }
    }
    if (pastedFiles.length > 0) {
      event.preventDefault();
      onAddFiles(pastedFiles);
    }
  }

  function handleDragOver(event: DragEvent<HTMLFormElement>) {
    if (!onAddFiles || disabled || running) return;
    event.preventDefault();
    if (!dragActive) setDragActive(true);
  }

  function handleDragLeave(event: DragEvent<HTMLFormElement>) {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
    setDragActive(false);
  }

  function handleDrop(event: DragEvent<HTMLFormElement>) {
    if (!onAddFiles || disabled || running) return;
    event.preventDefault();
    setDragActive(false);
    const dropped = Array.from(event.dataTransfer?.files ?? []);
    if (dropped.length > 0) {
      onAddFiles(dropped);
    }
  }

  const slash = /^\/([a-z]*)$/i.exec(input.trim());
  const slashQuery = slash?.[1].toLowerCase() ?? "";
  const slashActive = Boolean(slash) && !slashDismissed;
  const skillOpen = palette || slashActive;

  const atMatch = /(?:^|\s)@([^\s]*)$/.exec(input);
  const atQuery = atMatch?.[1] ?? "";
  const atActive = Boolean(atMatch) && !atDismissed && !skillOpen;
  const contextOpen = addContextOpen || atActive;

  const visibleSkills = useMemo(() => {
    if (!slashQuery) return BUILTIN_SKILLS;
    return BUILTIN_SKILLS.filter(
      (skill) =>
        skill.id.includes(slashQuery) ||
        skill.command.slice(1).startsWith(slashQuery) ||
        skill.titleZh.toLowerCase().includes(slashQuery) ||
        skill.titleEn.toLowerCase().includes(slashQuery),
    );
  }, [slashQuery]);

  const matchingRoles = useMemo(() => {
    if (!slashQuery) return [];
    const skillIds = new Set(visibleSkills.map((s) => s.id as string));
    return roles.filter(
      (item) => item.id.startsWith(slashQuery) && !skillIds.has(item.id),
    );
  }, [slashQuery, visibleSkills]);

  const selected = roles.find((item) => item.id === role);

  const attachedContextIds = useMemo(
    () => new Set(contextAttachments.map((c) => c.id)),
    [contextAttachments],
  );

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
  }, [skillOpen, slashQuery]);

  useEffect(() => {
    if (palette && !prevPaletteRef.current) {
      setAddContextOpen(false);
      localTextarea.current?.focus?.();
    }
    prevPaletteRef.current = palette;
  }, [palette]);

  // Baseline #3: Document-level pointerdown click-outside dismissal for both popovers
  useEffect(() => {
    if (
      (!skillOpen && !contextOpen) ||
      typeof document === "undefined" ||
      typeof document.addEventListener !== "function"
    ) {
      return;
    }
    const onPointerDown = (event: Event) => {
      const target = event.target as Node | null;
      const isInside = (el: HTMLElement | null) =>
        Boolean(
          el &&
            target &&
            (el === target || (typeof el.contains === "function" && el.contains(target))),
        );

      if (skillOpen && !isInside(skillPopoverRef.current) && !isInside(skillsTriggerRef.current)) {
        togglePaletteRef.current(false);
        setSlashDismissed(true);
      }
      if (
        contextOpen &&
        !isInside(addContextPopoverRef.current) &&
        !isInside(plusTriggerRef.current)
      ) {
        setAddContextOpen(false);
        setAtDismissed(true);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [skillOpen, contextOpen]);

  // Window Escape handler respecting modal z-index stacking
  useEffect(() => {
    if (
      (!skillOpen && !contextOpen) ||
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
      if (skillOpen) {
        if (slashRef.current) putRef.current("");
        togglePaletteRef.current(false);
        setSlashDismissed(true);
      }
      if (contextOpen) {
        setAddContextOpen(false);
        setAtDismissed(true);
      }
      localTextarea.current?.focus?.();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener?.("keydown", onKeyDown);
  }, [skillOpen, contextOpen]);

  function focusTextarea() {
    localTextarea.current?.focus?.();
  }

  function closeSkillPopover() {
    if (slash) put("");
    togglePalette(false);
    setSlashDismissed(true);
  }

  function closeContextPopover() {
    setAddContextOpen(false);
    setAtDismissed(true);
  }

  function mountSkill(skill: BuiltinSkillSpec) {
    closeSkillPopover();
    if (onSelectSkill) {
      onSelectSkill(skill);
    } else {
      setLocalSkill(skill);
      setLocalSkillParams(getDefaultSkillParams(skill));
      if (skill.id === "exam") {
        if (onToggleExam) onToggleExam();
        else open("exam");
      } else if (skill.id === "mock") {
        if (onStartMock) onStartMock();
        else start("mock");
      } else if (skill.panelIntent) {
        open(skill.panelIntent);
      }
    }
    focusTextarea();
  }

  function clearMountedSkill() {
    if (onClearSkill) onClearSkill();
    else {
      setLocalSkill(null);
      setLocalSkillParams({});
    }
    focusTextarea();
  }

  function changeSkillParam(key: string, value: string) {
    if (onChangeSkillParam) onChangeSkillParam(key, value);
    else setLocalSkillParams((prev) => ({ ...prev, [key]: value }));
  }

  function pickRole(id: Role) {
    selectRole(id);
    closeSkillPopover();
    if (id === "exam") open("exam");
    focusTextarea();
  }

  function handleAddContextItem(item: ContextAttachment) {
    if (atMatch) {
      const cleaned = input.replace(/(?:^|\s)@[^\s]*$/, "").trimEnd();
      put(cleaned);
    }
    onAddContext?.(item);
    focusTextarea();
  }

  const paletteActions: PaletteAction[] = [
    ...visibleSkills.map((skill) => ({
      key: `skill:${skill.id}`,
      run: () => mountSkill(skill),
    })),
    ...matchingRoles.map((item) => ({
      key: `role:${item.id}`,
      run: () => pickRole(item.id),
    })),
  ];

  const safeIndex =
    paletteActions.length > 0 ? Math.min(activeIndex, paletteActions.length - 1) : 0;

  optionRefs.current.length = paletteActions.length;

  useEffect(() => {
    if (skillOpen && navigated) {
      optionRefs.current[safeIndex]?.scrollIntoView?.({ block: "nearest" });
    }
  }, [skillOpen, navigated, safeIndex]);

  function inputKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.keyCode === 229 ||
      event.nativeEvent?.isComposing ||
      event.nativeEvent?.keyCode === 229
    ) {
      return;
    }

    if (skillOpen && paletteActions.length > 0) {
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

    if (event.key === "Escape" && (skillOpen || contextOpen)) {
      event.preventDefault();
      if (skillOpen) closeSkillPopover();
      if (contextOpen) closeContextPopover();
      return;
    }

    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    if (disabled || running) return;

    if (skillOpen && paletteActions.length > 0 && (slashActive || navigated || !input.trim())) {
      paletteActions[safeIndex]?.run();
      return;
    }
    if (!slashActive || !paletteActions.length) {
      send();
    }
  }

  const hasChips = attachments.length > 0 || contextAttachments.length > 0;

  return (
    <footer className="ia-chat-composer ia-chat-composer--minimal">
      <SkillLauncherPopover
        open={skillOpen}
        query={slashQuery}
        skills={visibleSkills}
        matchingRoles={matchingRoles}
        activeIndex={safeIndex}
        onActiveIndexChange={setActiveIndex}
        onSelectSkill={mountSkill}
        onSelectRole={pickRole}
        onClose={closeSkillPopover}
        disabled={disabled || running}
        popoverRef={skillPopoverRef}
        optionRefs={optionRefs}
      />

      <AddContextPopover
        open={contextOpen}
        query={atQuery}
        selectedModel={selectedModel}
        attachedIds={attachedContextIds}
        onPickDocFiles={() => triggerFilePicker(".pdf,.docx,.md,.txt,.zip")}
        onPickImageFiles={() => triggerFilePicker(".png,.jpg,.jpeg,.webp,.gif")}
        onAddContext={handleAddContextItem}
        onClose={closeContextPopover}
        disabled={disabled || running}
        popoverRef={addContextPopoverRef}
      />

      <form
        data-tour-id="composer"
        className={`ia-chat-composer-box${mockMode?.active ? " is-mock-answer" : ""}${dragActive ? " is-drag-active" : ""}`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        {onAddFiles && (
          <input
            ref={(el) => {
              localFileInput.current = el;
              if (fileInputRef) fileInputRef.current = el;
            }}
            type="file"
            multiple
            accept=".png,.jpg,.jpeg,.webp,.gif,.pdf,.docx,.md,.txt,.zip"
            className="cp-sr-only"
            data-testid="composer-file-input"
            aria-label={label("上传面经图片或文档", "Upload interview images or files")}
            disabled={disabled || running}
            onChange={(event) => {
              const picked = Array.from(event.target.files ?? []);
              if (picked.length > 0) onAddFiles(picked);
              event.target.value = "";
            }}
          />
        )}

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

        {activeSkill && !mockMode?.active && (
          <div className="cp-composer-skill-strip" data-testid="composer-active-skill-strip">
            <span className="cp-active-skill-pill" data-testid="composer-active-skill-pill">
              <SkillIcon icon={activeSkill.icon} size={13} />
              <strong>{label(activeSkill.titleZh, activeSkill.titleEn)}</strong>
              <button
                type="button"
                className="cp-active-skill-clear"
                data-testid="composer-active-skill-clear"
                onClick={clearMountedSkill}
                aria-label={label(`取消技能 ${activeSkill.titleZh}`, `Clear skill ${activeSkill.titleEn}`)}
              >
                <X size={12} aria-hidden="true" />
              </button>
            </span>

            {activeSkill.params.length > 0 && (
              <div className="cp-skill-params-row" data-testid="composer-skill-params">
                {activeSkill.params.map((param) => {
                  const val = skillParams[param.key] ?? param.defaultValue;
                  const paramLabel = label(param.labelZh, param.labelEn);
                  return (
                    <label key={param.key} className="cp-skill-param-pill">
                      <span className="cp-skill-param-label">{paramLabel}:</span>
                      <select
                        className="cp-skill-param-select"
                        data-testid={`skill-param-${param.key}`}
                        aria-label={paramLabel}
                        value={val}
                        disabled={disabled || running}
                        onChange={(event) => changeSkillParam(param.key, event.target.value)}
                      >
                        {param.options.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {label(opt.labelZh, opt.labelEn)}
                          </option>
                        ))}
                      </select>
                    </label>
                  );
                })}
              </div>
            )}

            {activeSkill.id === "exam" && onToggleExam && (
              <button
                type="button"
                className="cp-skill-quick-action"
                data-testid="skill-open-exam-panel"
                disabled={disabled || running}
                onClick={onToggleExam}
              >
                {label("展开组卷表单", "Exam form")}
              </button>
            )}
          </div>
        )}

        {hasChips && (
          <div
            className="cp-composer-attachments cp-composer-context-chips"
            data-testid="composer-attachment-tray"
          >
            {attachments.map((file, idx) => {
              const isImg = isImageFile(file);
              const kb = Math.max(1, Math.round(file.size / 1024));
              const fileKey = `${file.name}:${file.size}:${idx}`;
              const isPinned = pinnedFileKeys.has(fileKey);
              return (
                <span
                  key={fileKey}
                  className={`cp-composer-attach-chip${isPinned ? " is-pinned" : ""}`}
                >
                  {isImg ? <ImageIcon size={12} aria-hidden="true" /> : <FileText size={12} aria-hidden="true" />}
                  <span className="cp-composer-attach-name" title={file.name}>
                    {file.name}
                  </span>
                  <small className="cp-tabular">{kb}KB</small>
                  <button
                    type="button"
                    className={`cp-chip-pin-btn${isPinned ? " is-pinned" : ""}`}
                    data-testid={`context-pin-file-${idx}`}
                    aria-pressed={isPinned}
                    title={
                      isPinned
                        ? label("已固定为会话常驻，点击取消", "Pinned to session; click to unpin")
                        : label("点击固定为当前会话常驻", "Click to pin for this session")
                    }
                    onClick={() =>
                      setPinnedFileKeys((prev) => {
                        const next = new Set(prev);
                        if (next.has(fileKey)) next.delete(fileKey);
                        else next.add(fileKey);
                        return next;
                      })
                    }
                  >
                    <Pin size={11} aria-hidden="true" />
                  </button>
                  {onRemoveFile && (
                    <button
                      type="button"
                      className="cp-composer-attach-rm"
                      aria-label={label(`移除 ${file.name}`, `Remove ${file.name}`)}
                      onClick={() => onRemoveFile(idx)}
                    >
                      ×
                    </button>
                  )}
                </span>
              );
            })}

            {contextAttachments.map((chip) => {
              const isPinned = Boolean(chip.pinned);
              return (
                <span
                  key={chip.id}
                  className={`cp-composer-attach-chip cp-context-chip${isPinned ? " is-pinned" : ""}`}
                  data-testid={`composer-context-chip-${chip.id}`}
                >
                  {renderContextIcon(chip.kind)}
                  <span className="cp-composer-attach-name" title={chip.subtitle || chip.label}>
                    {chip.label}
                  </span>
                  {isPinned && (
                    <small className="cp-chip-pin-tag">{label("常驻", "Pinned")}</small>
                  )}
                  <button
                    type="button"
                    className={`cp-chip-pin-btn${isPinned ? " is-pinned" : ""}`}
                    data-testid={`context-pin-${chip.id}`}
                    aria-pressed={isPinned}
                    aria-label={
                      isPinned
                        ? label(`取消固定 ${chip.label}`, `Unpin ${chip.label}`)
                        : label(`固定 ${chip.label} 为会话常驻`, `Pin ${chip.label} to session`)
                    }
                    title={
                      isPinned
                        ? label("已固定为会话常驻 · 点击取消", "Pinned to session · click to unpin")
                        : label("仅本条消息消费 · 点击 📌 固定常驻", "Turn-scoped · click 📌 to pin for session")
                    }
                    onClick={() => onTogglePinContext?.(chip.id)}
                  >
                    <Pin size={11} aria-hidden="true" />
                  </button>
                  {onRemoveContext && (
                    <button
                      type="button"
                      className="cp-composer-attach-rm"
                      data-testid={`context-rm-${chip.id}`}
                      aria-label={label(`移除 ${chip.label}`, `Remove ${chip.label}`)}
                      onClick={() => onRemoveContext(chip.id)}
                    >
                      ×
                    </button>
                  )}
                </span>
              );
            })}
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
          onPaste={handlePaste}
          onChange={(event) => {
            setSlashDismissed(false);
            setAtDismissed(false);
            put(event.target.value);
          }}
          placeholder={
            placeholderOverride ||
            (mockMode?.active
              ? label(
                  "写下你对当前面试问题的回答，完成后点击右侧提交回答…",
                  "Write your answer to the current interview question, then submit…",
                )
              : activeSkill
                ? label(
                    `已挂载 ${activeSkill.command}：直接按 Enter 立即启动，或补充你的项目/题目要求…`,
                    `${activeSkill.command} ready: press Enter to launch with defaults, or add specifics…`,
                  )
                : label(
                    "直接提问，输入 / 调出 11 项面试技能，或输入 @ 挂载项目、题库与链接…",
                    "Ask anything, type / for 11 interview skills, or @ to attach projects, questions & links…",
                  ))
          }
        />

        <div className="ia-chat-actions ia-chat-composer-actions ia-composer-minimal-bar">
          <div className="ia-composer-minimal-left" data-tour-id="composer-pills">
            <button
              ref={plusTriggerRef}
              type="button"
              className={`ia-composer-toolbar-pill${contextOpen ? " is-active" : ""}`}
              data-testid="composer-plus-trigger"
              aria-expanded={contextOpen}
              aria-label={label("添加上下文（文件、链接或 @ 站内资产）", "Add Context (files, links, or @ assets)")}
              title={label("添加上下文（也可输入 @）", "Add Context (or type @)")}
              disabled={disabled || running}
              onClick={() => {
                const next = !contextOpen;
                if (next) {
                  togglePalette(false);
                  setSlashDismissed(true);
                  setAtDismissed(false);
                } else {
                  setAtDismissed(true);
                }
                setAddContextOpen(next);
              }}
            >
              <KitIcon name="plus" size={14} />
              <span className="ia-composer-toolbar-label">{label("添加上下文", "Add Context")}</span>
            </button>

            <button
              ref={skillsTriggerRef}
              type="button"
              className={`ia-composer-toolbar-pill${skillOpen ? " is-active" : ""}`}
              data-testid="composer-skills-trigger"
              aria-expanded={skillOpen}
              aria-label={label("打开 11 项内置面试技能", "Open 11 built-in interview skills")}
              title={label("面试与备战技能（也可输入 /）", "Interview & prep skills (or type /)")}
              disabled={disabled || running}
              onClick={() => {
                const next = !skillOpen;
                if (skillOpen && slash) put("");
                if (next) {
                  setAddContextOpen(false);
                  setAtDismissed(true);
                  setSlashDismissed(false);
                } else {
                  setSlashDismissed(true);
                }
                togglePalette(next);
                if (next) focusTextarea();
              }}
            >
              <code className="ia-composer-slash-glyph" aria-hidden="true">/</code>
              <span className="ia-composer-toolbar-label">{label("技能", "Skills")}</span>
            </button>

            {status && <span role="status">{status}</span>}
          </div>

          <div className="ia-composer-minimal-right">
            <ModelPickerButton
              sessionId={sessionId}
              sessionModelId={sessionModelId}
              selectedModel={selectedModel}
              onSelectModel={handleModelSelect}
              hasImageAttachment={hasImageAttachment}
              disabled={disabled || running}
              onWillOpen={() => {
                togglePalette(false);
                setAddContextOpen(false);
              }}
            />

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
                disabled={!hasSendableContent || disabled}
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

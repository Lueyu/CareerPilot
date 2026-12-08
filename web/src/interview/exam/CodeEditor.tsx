import { useEffect, useMemo, useRef, useState } from "react";
import { Compartment, EditorState, type Extension } from "@codemirror/state";
import {
  EditorView,
  drawSelection,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
  placeholder as cmPlaceholder,
} from "@codemirror/view";
import {
  HighlightStyle,
  bracketMatching,
  foldGutter,
  foldKeymap,
  indentOnInput,
  indentUnit,
  syntaxHighlighting,
} from "@codemirror/language";
import { defaultKeymap, history, historyKeymap, indentWithTab, toggleComment } from "@codemirror/commands";
import { closeBrackets, closeBracketsKeymap } from "@codemirror/autocomplete";
import { python } from "@codemirror/lang-python";
import { javascript } from "@codemirror/lang-javascript";
import { go } from "@codemirror/lang-go";
import { java } from "@codemirror/lang-java";
import { sql } from "@codemirror/lang-sql";
import { json } from "@codemirror/lang-json";
import { tags } from "@lezer/highlight";
import { Maximize2, Minimize2, RotateCcw } from "lucide-react";
import { useCopy } from "./examState";

export type SupportedCodeLang =
  | "python"
  | "typescript"
  | "javascript"
  | "go"
  | "java"
  | "sql"
  | "json"
  | "plaintext";

export const CODE_LANGUAGE_OPTIONS: readonly { id: SupportedCodeLang; label: string; comment: string }[] = [
  { id: "python", label: "Python", comment: "#" },
  { id: "typescript", label: "TypeScript", comment: "//" },
  { id: "javascript", label: "JavaScript", comment: "//" },
  { id: "go", label: "Go", comment: "//" },
  { id: "java", label: "Java", comment: "//" },
  { id: "sql", label: "SQL", comment: "--" },
  { id: "json", label: "JSON", comment: "//" },
  { id: "plaintext", label: "Plain Text", comment: "#" },
];

export function inferCodeLanguage(
  explicit?: string | null,
  snippet?: string | null,
  title?: string | null,
): SupportedCodeLang {
  const norm = (explicit ?? "").trim().toLowerCase();
  if (norm === "py" || norm === "python" || norm === "python3") return "python";
  if (norm === "ts" || norm === "tsx" || norm === "typescript") return "typescript";
  if (norm === "js" || norm === "jsx" || norm === "javascript") return "javascript";
  if (norm === "go" || norm === "golang") return "go";
  if (norm === "java") return "java";
  if (norm === "sql" || norm === "postgres" || norm === "postgresql" || norm === "mysql") return "sql";
  if (norm === "json") return "json";
  if (norm === "text" || norm === "plaintext") return "plaintext";

  const probe = `${title ?? ""}\n${snippet ?? ""}`.toLowerCase();
  if (/\b(typescript|interface\s+\w+|:\s*promise<|readonly\s+\w+)\b/.test(probe)) return "typescript";
  if (/\b(func\s+\w+\(|package\s+\w+|goroutine|chan\s+|golang)\b/.test(probe)) return "go";
  if (/\b(public\s+class|synchronized|completablefuture|concurrenthashmap)\b/.test(probe)) return "java";
  if (/\b(select\s+.+\s+from\s+|create\s+table|group\s+by|window\s+function)\b/.test(probe)) return "sql";
  if (/\b(javascript|const\s+\w+\s*=\s*\(|async\s+function)\b/.test(probe)) return "javascript";
  return "python";
}

function languageExtension(lang: SupportedCodeLang): Extension {
  switch (lang) {
    case "python":
      return python();
    case "typescript":
      return javascript({ typescript: true, jsx: true });
    case "javascript":
      return javascript({ jsx: true });
    case "go":
      return go();
    case "java":
      return java();
    case "sql":
      return sql();
    case "json":
      return json();
    default:
      return [];
  }
}

const obsidianSyntax = HighlightStyle.define([
  { tag: tags.keyword, color: "#c084fc", fontWeight: "600" },
  { tag: [tags.name, tags.deleted, tags.character, tags.macroName], color: "#e4e4ec" },
  { tag: [tags.function(tags.variableName), tags.labelName], color: "#60a5fa" },
  { tag: [tags.color, tags.constant(tags.name), tags.standard(tags.name)], color: "#f59e0b" },
  { tag: [tags.definition(tags.name), tags.separator], color: "#f4f4f6" },
  { tag: [tags.typeName, tags.className, tags.number, tags.changed, tags.annotation], color: "#34d399" },
  { tag: [tags.operator, tags.operatorKeyword, tags.url, tags.escape, tags.regexp], color: "#38bdf8" },
  { tag: [tags.meta, tags.comment], color: "#717186", fontStyle: "italic" },
  { tag: tags.string, color: "#fbbf24" },
  { tag: tags.bool, color: "#fb7185" },
]);

const obsidianTheme = EditorView.theme(
  {
    "&": {
      backgroundColor: "#0c0c12",
      color: "#f4f4f6",
      fontSize: "13.5px",
      fontFamily: "var(--cp-font-mono, 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace)",
      height: "100%",
    },
    ".cm-scroller": {
      overflow: "auto",
      lineHeight: "1.62",
      fontFamily: "inherit",
    },
    ".cm-content": {
      caretColor: "#9e9af9",
      padding: "12px 0",
      minHeight: "300px",
    },
    ".cm-gutters": {
      backgroundColor: "#11111a",
      color: "#6b6b80",
      borderRight: "1px solid rgba(255,255,255,0.07)",
      paddingRight: "6px",
    },
    ".cm-activeLineGutter": {
      backgroundColor: "rgba(92, 86, 220, 0.16)",
      color: "#b8b5ff",
    },
    ".cm-activeLine": {
      backgroundColor: "rgba(92, 86, 220, 0.08)",
    },
    "&.cm-focused .cm-cursor": {
      borderLeftColor: "#9e9af9",
      borderLeftWidth: "2px",
    },
    "&.cm-focused .cm-selectionBackground, ::selection": {
      backgroundColor: "rgba(92, 86, 220, 0.34)",
    },
    ".cm-matchingBracket": {
      backgroundColor: "rgba(92, 86, 220, 0.35)",
      outline: "1px solid rgba(158, 154, 249, 0.55)",
    },
    ".cm-placeholder": {
      color: "#66667b",
    },
  },
  { dark: true },
);

export interface CodeEditorProps {
  value: string;
  onChange: (next: string) => void;
  language: SupportedCodeLang;
  onLanguageChange: (lang: SupportedCodeLang) => void;
  starterCode?: string | null;
  codeSnippet?: string | null;
  disabled?: boolean;
  placeholder?: string;
  ariaLabel?: string;
  onTabUsed?: () => void;
  onTemplateReset?: () => void;
  onFullscreenToggle?: (fullscreen: boolean) => void;
  extraToolbarSlot?: React.ReactNode;
}

function canMountCodeMirror(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof document !== "undefined" &&
    typeof Range !== "undefined" &&
    typeof document.createRange === "function"
  );
}

export function CodeEditor({
  value,
  onChange,
  language,
  onLanguageChange,
  starterCode,
  codeSnippet,
  disabled = false,
  placeholder,
  ariaLabel,
  onTabUsed,
  onTemplateReset,
  onFullscreenToggle,
  extraToolbarSlot,
}: CodeEditorProps) {
  const copy = useCopy();
  const hostRef = useRef<HTMLDivElement | null>(null);
  const viewRef = useRef<EditorView | null>(null);
  const langCompartment = useRef(new Compartment());
  const readOnlyCompartment = useRef(new Compartment());
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const onTabUsedRef = useRef(onTabUsed);
  onTabUsedRef.current = onTabUsed;
  const valueRef = useRef(value);
  valueRef.current = value;

  const [fullscreen, setFullscreen] = useState(false);
  const [cursorInfo, setCursorInfo] = useState({ line: 1, col: 1, lines: 1 });
  const supportsCm = useMemo(() => canMountCodeMirror(), []);

  useEffect(() => {
    if (!fullscreen || typeof window === "undefined") return;
    const onEsc = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setFullscreen(false);
        onFullscreenToggle?.(false);
      }
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [fullscreen, onFullscreenToggle]);

  useEffect(() => {
    if (!supportsCm || !hostRef.current) return;
    const host = hostRef.current;

    const tabTracker = keymap.of([
      {
        key: "Tab",
        run: (v) => {
          onTabUsedRef.current?.();
          return indentWithTab.run ? indentWithTab.run(v) : false;
        },
        shift: indentWithTab.shift,
      },
      {
        key: "Mod-/",
        run: toggleComment,
      },
    ]);

    const state = EditorState.create({
      doc: valueRef.current,
      extensions: [
        lineNumbers(),
        highlightActiveLineGutter(),
        highlightActiveLine(),
        history(),
        foldGutter(),
        drawSelection(),
        indentOnInput(),
        indentUnit.of("    "),
        bracketMatching(),
        closeBrackets(),
        obsidianTheme,
        syntaxHighlighting(obsidianSyntax),
        langCompartment.current.of(languageExtension(language)),
        readOnlyCompartment.current.of([
          EditorState.readOnly.of(disabled),
          EditorView.editable.of(!disabled),
        ]),
        placeholder ? cmPlaceholder(placeholder) : [],
        keymap.of([...closeBracketsKeymap, ...defaultKeymap, ...historyKeymap, ...foldKeymap]),
        tabTracker,
        EditorView.updateListener.of((update) => {
          if (update.docChanged) {
            const text = update.state.doc.toString();
            valueRef.current = text;
            onChangeRef.current(text);
          }
          if (update.selectionSet || update.docChanged) {
            const head = update.state.selection.main.head;
            const lineObj = update.state.doc.lineAt(head);
            setCursorInfo({
              line: lineObj.number,
              col: head - lineObj.from + 1,
              lines: update.state.doc.lines,
            });
          }
        }),
      ],
    });

    const view = new EditorView({ state, parent: host });
    viewRef.current = view;

    return () => {
      view.destroy();
      viewRef.current = null;
    };
  }, [supportsCm, placeholder]);

  // Keep external value changes (e.g. question switch, draft reconcile, reset, voice insert) synced
  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const current = view.state.doc.toString();
    if (current !== value) {
      view.dispatch({
        changes: { from: 0, to: current.length, insert: value },
      });
    }
  }, [value]);

  // Reconfigure language dynamically without remounting editor
  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    view.dispatch({
      effects: langCompartment.current.reconfigure(languageExtension(language)),
    });
  }, [language]);

  // Reconfigure readOnly dynamically
  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    view.dispatch({
      effects: readOnlyCompartment.current.reconfigure([
        EditorState.readOnly.of(disabled),
        EditorView.editable.of(!disabled),
      ]),
    });
  }, [disabled]);

  function handleResetStarter() {
    const template = starterCode || codeSnippet || "";
    if (!template) return;
    onChange(template);
    onTemplateReset?.();
  }

  function handleToggleFullscreen() {
    setFullscreen((cur) => {
      const next = !cur;
      onFullscreenToggle?.(next);
      return next;
    });
  }

  function handleInsertSymbol(token: string) {
    if (disabled) return;
    const textToInsert = token === "Tab" ? "    " : token;
    if (token === "Tab") onTabUsed?.();
    const view = viewRef.current;
    if (view) {
      const { from, to } = view.state.selection.main;
      view.dispatch({
        changes: { from, to, insert: textToInsert },
        selection: { anchor: from + textToInsert.length },
      });
      view.focus();
      return;
    }
    onChange(`${valueRef.current}${textToInsert}`);
  }

  const lineCount = value ? value.split("\n").length : 1;

  return (
    <div
      className={`cp-mini-ide${fullscreen ? " is-fullscreen" : ""}`}
      data-testid="exam-code-mini-ide"
      data-language={language}
    >
      <div className="cp-mini-ide-toolbar">
        <div className="cp-mini-ide-toolbar-left">
          <span className="cp-mini-ide-dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          <label className="cp-mini-ide-lang-wrap">
            <span className="sr-only">{copy("编程语言", "Programming language")}</span>
            <select
              className="cp-mini-ide-lang"
              value={language}
              disabled={disabled}
              aria-label={copy("选择代码语言", "Select code language")}
              onChange={(ev) => onLanguageChange(ev.target.value as SupportedCodeLang)}
            >
              {CODE_LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
          <span className="cp-mini-ide-shortcut-hint">
            Tab = 4 spaces · Ctrl+/ {copy("注释", "comment")}
          </span>
        </div>

        <div className="cp-mini-ide-toolbar-right">
          {extraToolbarSlot}
          {(starterCode || codeSnippet) && (
            <button
              type="button"
              className="cp-mini-ide-tool-btn"
              disabled={disabled}
              data-testid="ide-reset-template-btn"
              onClick={handleResetStarter}
              title={
                starterCode
                  ? copy("重置为题目起始模板", "Reset to starter template")
                  : copy("载入题干代码片段到编辑器", "Load snippet into editor")
              }
            >
              <RotateCcw size={13} aria-hidden="true" />
              <span>
                {starterCode
                  ? copy("重置模板", "Reset template")
                  : copy("载入题干代码", "Load snippet")}
              </span>
            </button>
          )}
          <button
            type="button"
            className="cp-mini-ide-tool-btn"
            data-testid="ide-fullscreen-btn"
            onClick={handleToggleFullscreen}
            aria-pressed={fullscreen}
            title={fullscreen ? copy("退出全屏 (Esc)", "Exit fullscreen (Esc)") : copy("全屏编辑", "Fullscreen editor")}
          >
            {fullscreen ? (
              <Minimize2 size={13} aria-hidden="true" />
            ) : (
              <Maximize2 size={13} aria-hidden="true" />
            )}
            <span>{fullscreen ? copy("退出全屏", "Exit") : copy("全屏", "Expand")}</span>
          </button>
        </div>
      </div>

      <div className="cp-mini-ide-surface" role="region" aria-label={ariaLabel || copy("代码编辑器", "Code editor")}>
        {supportsCm ? (
          <div ref={hostRef} className="cp-mini-ide-cm-host" />
        ) : (
          <textarea
            className="cp-mini-ide-fallback-textarea"
            rows={14}
            maxLength={30000}
            disabled={disabled}
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
            aria-label={ariaLabel || copy("我的代码", "My code")}
            placeholder={placeholder}
            value={value}
            onChange={(ev) => onChange(ev.target.value)}
            onKeyDown={(ev) => {
              if (ev.key === "Tab") {
                ev.preventDefault();
                onTabUsed?.();
                const el = ev.currentTarget;
                const s = el.selectionStart ?? value.length;
                const e = el.selectionEnd ?? value.length;
                onChange(`${value.slice(0, s)}    ${value.slice(e)}`);
              }
            }}
          />
        )}
      </div>

      {!disabled && (
        <div
          className="cp-m-code-symbar"
          role="toolbar"
          aria-label={copy("常用编程符号快捷栏", "Mobile code symbol bar")}
          data-testid="mobile-code-symbol-bar"
        >
          {["Tab", "{", "}", "(", ")", "[", "]", ":", "=", "_", "->"].map((sym) => (
            <button
              key={sym}
              type="button"
              className={`cp-m-sym-key cp-tabular${sym === "Tab" ? " is-wide" : ""}`}
              onMouseDown={(ev) => ev.preventDefault()}
              onClick={() => handleInsertSymbol(sym)}
            >
              {sym}
            </button>
          ))}
        </div>
      )}

      <footer className="cp-mini-ide-statusbar" data-testid="ide-status-bar">
        <span className="cp-mini-ide-honest-badge">
          {copy(
            "静态 Rubric 评审 · 不执行代码 (NOT_EXECUTED)",
            "Static Rubric Review · Code Not Executed (NOT_EXECUTED)",
          )}
        </span>
        <span className="cp-mini-ide-cursor cp-tabular">
          Ln {cursorInfo.line}, Col {cursorInfo.col} · {supportsCm ? cursorInfo.lines : lineCount}{" "}
          {copy("行", "lines")} · {value.length} {copy("字符", "chars")}
        </span>
      </footer>
    </div>
  );
}

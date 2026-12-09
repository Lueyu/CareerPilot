import { workspaceStorageKey } from "../../api/client";
import type { Locale } from "../../i18n";
import type { ClientEffect, InterviewerPressure } from "./model";

export interface ClientEffectHandlers {
  setTheme?: (pref: "light" | "dark" | "system") => void;
  setLocale?: (locale: Locale) => void;
  setTactileSound?: (enabled: boolean) => void;
  setSessionModel?: (modelId: string) => void;
  setInterviewerPressure?: (mode: InterviewerPressure, interruptEnabled?: boolean) => void;
  switchWorkspace?: (slug: string) => void | Promise<void>;
  refreshSession?: () => void | Promise<void>;
}

const APPLIED_STORAGE_PREFIX = "cp-nl-effects-applied:";

function hasAppliedKey(dedupKey: string): boolean {
  try {
    if (typeof sessionStorage === "undefined") return false;
    return sessionStorage.getItem(APPLIED_STORAGE_PREFIX + dedupKey) === "1";
  } catch {
    return false;
  }
}

function markAppliedKey(dedupKey: string): void {
  try {
    if (typeof sessionStorage === "undefined") return;
    sessionStorage.setItem(APPLIED_STORAGE_PREFIX + dedupKey, "1");
  } catch {
    /* ignore storage quota errors */
  }
}

export function applyClientEffects(
  effects: ClientEffect[] | null | undefined,
  handlers: ClientEffectHandlers,
  dedupKey?: string,
): number {
  if (!Array.isArray(effects) || effects.length === 0) return 0;
  if (dedupKey && hasAppliedKey(dedupKey)) return 0;

  let applied = 0;
  for (const eff of effects) {
    if (!eff || typeof eff !== "object") continue;
    switch (eff.type) {
      case "refresh_context":
        if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
          window.dispatchEvent(new Event("interview-context-changed"));
        }
        applied += 1;
        break;
      case "refresh_session":
        void handlers.refreshSession?.();
        applied += 1;
        break;
      case "set_theme":
        if (eff.value === "light" || eff.value === "dark" || eff.value === "system") {
          handlers.setTheme?.(eff.value);
          applied += 1;
        }
        break;
      case "set_locale":
        if (eff.value === "zh-CN" || eff.value === "en") {
          handlers.setLocale?.(eff.value);
          applied += 1;
        }
        break;
      case "set_tactile_sound":
        if (typeof eff.enabled === "boolean") {
          handlers.setTactileSound?.(eff.enabled);
          applied += 1;
        }
        break;
      case "set_session_model":
        if (typeof eff.model_id === "string") {
          handlers.setSessionModel?.(eff.model_id);
          if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
            window.dispatchEvent(
              new CustomEvent("cp-chat-model-updated", { detail: { modelId: eff.model_id } }),
            );
          }
          applied += 1;
        }
        break;
      case "set_interviewer_pressure":
        if (eff.mode === "gentle" || eff.mode === "realistic" || eff.mode === "stress") {
          handlers.setInterviewerPressure?.(eff.mode, eff.interrupt_enabled);
          applied += 1;
        }
        break;
      case "switch_workspace":
        if (typeof eff.slug === "string" && eff.slug.trim()) {
          void handlers.switchWorkspace?.(eff.slug.trim());
          applied += 1;
        }
        break;
      case "toggle_question_favorite":
        if (typeof eff.short_code === "string" && eff.short_code.trim()) {
          try {
            const key = workspaceStorageKey("interview-library-favorites");
            const raw = typeof localStorage !== "undefined" ? localStorage.getItem(key) : null;
            const current: string[] = raw ? JSON.parse(raw) : [];
            const set = new Set(Array.isArray(current) ? current : []);
            if (eff.favorited === false) set.delete(eff.short_code);
            else set.add(eff.short_code);
            if (typeof localStorage !== "undefined") {
              localStorage.setItem(key, JSON.stringify([...set]));
            }
          } catch {
            /* ignore storage errors */
          }
          applied += 1;
        }
        break;
      default:
        break;
    }
  }
  if (dedupKey && applied > 0) {
    markAppliedKey(dedupKey);
  }
  return applied;
}

export function detectDirectUploadIntent(
  instruction: string,
): "knowledge_document" | "ephemeral_project_upload" | "interview_notes" {
  const text = (instruction || "").trim();
  if (!text) return "interview_notes";
  if (
    /(?:存到|上传到?|导入到?|加入|放到?).{0,6}(?:知识库|资料库|文档库|rag)|\b(?:knowledge\s*base|rag\s*doc)\b/i.test(
      text,
    )
  ) {
    return "knowledge_document";
  }
  if (
    /(?:导入|解析|扫描).{0,6}(?:项目|简历项目|作品集|源码包)|\b(?:import\s+project|project\s+resume)\b/i.test(
      text,
    )
  ) {
    return "ephemeral_project_upload";
  }
  return "interview_notes";
}

import { useEffect, useRef, type PointerEvent } from "react";
import { Link } from "react-router-dom";
import { Mic, Square, X } from "lucide-react";
import { useVoiceRecorder } from "./useVoiceRecorder";
import "./voice.css";

interface HoldToTalkButtonProps {
  onTranscript: (text: string) => void;
  onRecordingChange?: (active: boolean) => void;
  disabled?: boolean;
  english?: boolean;
  variant?: "bar" | "compact";
  enableHotkey?: boolean;
  testId?: string;
}

const SLIDE_CANCEL_PX = 48;
const HOLD_THRESHOLD_MS = 240;

function formatMmSs(sec: number): string {
  const whole = Math.max(0, Math.floor(sec));
  const mm = String(Math.floor(whole / 60)).padStart(2, "0");
  const ss = String(whole % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

export function HoldToTalkButton({
  onTranscript,
  onRecordingChange,
  disabled = false,
  english = false,
  variant = "bar",
  enableHotkey = false,
  testId = "voice-hold-to-talk",
}: HoldToTalkButtonProps) {
  const label = (zh: string, en: string) => (english ? en : zh);
  const recorder = useVoiceRecorder({
    maxSeconds: 60,
    onTranscript: (text) => onTranscript(text),
    english,
  });

  const pointerDownAtRef = useRef<number>(0);
  const startYRef = useRef<number>(0);
  const cancellingRef = useRef<boolean>(false);
  const holdModeRef = useRef<boolean>(false);
  const hotkeyActiveRef = useRef<boolean>(false);
  const toastRef = useRef<HTMLDivElement>(null);

  const hasFeedback = Boolean(recorder.error || recorder.notice);

  // Baseline #4: click anywhere outside .cp-voice-toast immediately dismisses voice feedback
  useEffect(() => {
    if (
      !hasFeedback ||
      typeof document === "undefined" ||
      typeof document.addEventListener !== "function"
    ) {
      return;
    }
    const onPointerDown = (event: Event) => {
      const target = event.target as Node | null;
      const toast = toastRef.current;
      if (
        toast &&
        target &&
        (toast === target || (typeof toast.contains === "function" && toast.contains(target)))
      ) {
        return;
      }
      recorder.clearFeedback();
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [hasFeedback, recorder.clearFeedback]);

  // Baseline #4: auto-dismiss non-actionable transient errors/notices after 5000ms
  useEffect(() => {
    if (!hasFeedback || recorder.needsAsrConfig) return;
    const timer = setTimeout(() => {
      recorder.clearFeedback();
    }, 5000);
    return () => clearTimeout(timer);
  }, [hasFeedback, recorder.error, recorder.notice, recorder.needsAsrConfig, recorder.clearFeedback]);

  // Optional Alt+Space hold-to-talk shortcut for desktop chat composer
  useEffect(() => {
    if (!enableHotkey || disabled || typeof window === "undefined") return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.altKey && event.code === "Space" && !event.repeat) {
        event.preventDefault();
        if (!hotkeyActiveRef.current && recorder.phase === "idle") {
          hotkeyActiveRef.current = true;
          void recorder.startRecording();
        }
      }
    };
    const onKeyUp = (event: KeyboardEvent) => {
      if (hotkeyActiveRef.current && (event.code === "Space" || event.key === "Alt")) {
        hotkeyActiveRef.current = false;
        if (recorder.phase === "recording") {
          recorder.stopAndTranscribe();
        } else if (recorder.phase === "cancelling") {
          recorder.cancelRecording();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [disabled, enableHotkey, recorder]);

  const isRecording = recorder.phase === "recording" || recorder.phase === "cancelling";
  const isTranscribing = recorder.phase === "transcribing";
  const isFallbackListening = recorder.phase === "fallback_listening";

  useEffect(() => {
    const active = isRecording || isFallbackListening;
    onRecordingChange?.(active);
    if (typeof document !== "undefined" && document.documentElement) {
      if (active) document.documentElement.dataset.cpMobileRecording = "true";
      else delete document.documentElement.dataset.cpMobileRecording;
    }
    return () => {
      if (typeof document !== "undefined" && document.documentElement) {
        delete document.documentElement.dataset.cpMobileRecording;
      }
    };
  }, [isRecording, isFallbackListening, onRecordingChange]);

  function handlePointerDown(event: PointerEvent<HTMLButtonElement>) {
    if (disabled || isTranscribing) return;
    if (event.button !== 0 && event.pointerType === "mouse") return;
    if (isFallbackListening) {
      recorder.stopBrowserFallback();
      return;
    }
    if (isRecording) {
      // Tap-to-stop when in toggled recording mode
      recorder.stopAndTranscribe();
      return;
    }
    event.preventDefault();
    try {
      event.currentTarget.setPointerCapture?.(event.pointerId);
    } catch {
      /* ignore capture errors in headless tests */
    }
    pointerDownAtRef.current = Date.now();
    startYRef.current = event.clientY;
    cancellingRef.current = false;
    holdModeRef.current = true;
    void recorder.startRecording();
  }

  function handlePointerMove(event: PointerEvent<HTMLButtonElement>) {
    if (!holdModeRef.current || !isRecording) return;
    const deltaY = startYRef.current - event.clientY;
    const shouldCancel = deltaY >= SLIDE_CANCEL_PX;
    if (shouldCancel !== cancellingRef.current) {
      cancellingRef.current = shouldCancel;
      recorder.setCancelling(shouldCancel);
    }
  }

  function handlePointerUp() {
    if (!holdModeRef.current) return;
    holdModeRef.current = false;
    const heldMs = Date.now() - pointerDownAtRef.current;
    if (cancellingRef.current) {
      cancellingRef.current = false;
      recorder.cancelRecording();
      return;
    }
    // Press-and-hold (>=240ms) stops and transcribes on release; quick tap stays recording until stopped
    if (heldMs >= HOLD_THRESHOLD_MS) {
      recorder.stopAndTranscribe();
    }
  }

  function handlePointerCancel() {
    if (!holdModeRef.current) return;
    holdModeRef.current = false;
    cancellingRef.current = false;
    recorder.cancelRecording();
  }

  return (
    <div
      className={`cp-voice-wrap cp-voice-wrap--${variant}${isRecording ? " is-recording" : ""}${recorder.phase === "cancelling" ? " is-cancelling" : ""}`}
      data-testid={testId}
    >
      {isRecording ? (
        <div
          className={`cp-voice-live-bar${recorder.phase === "cancelling" ? " is-cancelling" : ""}`}
          role="status"
          aria-live="polite"
        >
          <span className="cp-voice-rec-dot" aria-hidden="true" />
          <span className="cp-voice-waveform" aria-hidden="true">
            {recorder.levels.map((lv, idx) => (
              <span
                key={idx}
                className="cp-voice-bar"
                style={{ height: `${Math.round(4 + lv * 14)}px` }}
              />
            ))}
          </span>
          <span className="cp-voice-timer cp-tabular">
            {formatMmSs(recorder.elapsedSeconds)} / {formatMmSs(recorder.maxSeconds)}
          </span>
          <span className="cp-voice-hint">
            {recorder.phase === "cancelling"
              ? label("松手取消录音", "Release to cancel")
              : label("松手转写 · 上滑取消", "Release to transcribe · slide up to cancel")}
          </span>
          <button
            type="button"
            className="cp-voice-mini-btn is-stop"
            onClick={() => recorder.stopAndTranscribe()}
            aria-label={label("停止并转写", "Stop and transcribe")}
          >
            <Square size={11} aria-hidden="true" />
            <span>{label("转写", "Done")}</span>
          </button>
          <button
            type="button"
            className="cp-voice-mini-btn is-cancel"
            onClick={() => recorder.cancelRecording()}
            aria-label={label("取消录音", "Cancel recording")}
          >
            <X size={12} aria-hidden="true" />
          </button>
        </div>
      ) : isFallbackListening ? (
        <div className="cp-voice-live-bar is-fallback" role="status" aria-live="polite">
          <span className="cp-voice-rec-dot" aria-hidden="true" />
          <span className="cp-voice-hint">
            {recorder.browserInterim
              ? recorder.browserInterim
              : label("浏览器语音识别中…", "Browser listening…")}
          </span>
          <button
            type="button"
            className="cp-voice-mini-btn is-stop"
            onClick={() => recorder.stopBrowserFallback()}
          >
            <Square size={11} aria-hidden="true" />
            <span>{label("停止", "Stop")}</span>
          </button>
        </div>
      ) : (
        <button
          type="button"
          className={`cp-voice-trigger cp-voice-trigger--${variant}${isTranscribing ? " is-transcribing" : ""}`}
          disabled={disabled || isTranscribing}
          aria-label={
            isTranscribing
              ? label("语音转写中", "Transcribing voice")
              : label("按住说话转文字（云端 ASR）", "Hold to talk (Cloud ASR)")
          }
          title={
            enableHotkey
              ? label("按住说话转文字（也可按住 Alt+Space 或单击开始/结束）", "Hold to talk (or Alt+Space / click to toggle)")
              : label("按住说话转文字（或单击开始/结束）", "Hold to talk (or click to toggle)")
          }
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerCancel}
        >
          <Mic size={variant === "compact" ? 13 : 14} aria-hidden="true" />
          {variant === "bar" && (
            <span>
              {isTranscribing
                ? label("SenseVoice 转写中…", "Transcribing…")
                : label("按住说话", "Hold to talk")}
            </span>
          )}
          {variant === "compact" && isTranscribing && (
            <span>{label("转写中…", "…")}</span>
          )}
        </button>
      )}

      {hasFeedback && (
        <div
          ref={toastRef}
          className={`cp-voice-toast${recorder.error ? " is-error" : ""}`}
          role="status"
          data-testid={`${testId}-status`}
        >
          <span>{recorder.error || recorder.notice}</span>
          {recorder.needsAsrConfig && (
            <span className="cp-voice-toast-actions">
              <Link to="/settings#asr" className="cp-voice-toast-link">
                {label("去设置配置 ASR", "Configure ASR")}
              </Link>
              {recorder.canUseBrowserFallback && (
                <button
                  type="button"
                  className="cp-voice-toast-btn"
                  onClick={() => recorder.startBrowserFallback()}
                >
                  {label("改用浏览器语音", "Use browser speech")}
                </button>
              )}
            </span>
          )}
          <button
            type="button"
            className="cp-voice-toast-close"
            onClick={() => recorder.clearFeedback()}
            aria-label={label("关闭提示", "Dismiss")}
          >
            <X size={11} aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  );
}

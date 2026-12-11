import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import { Lock, Mic, Pause, Play, Send, Sparkles, Square, Volume2, VolumeX, X } from "lucide-react";
import { api, workspaceStorageKey, type AsrHotwordCorrection } from "../../api/client";
import { PolicyDecisionCard } from "../chat/PolicyDecisionCard";
import type { InterviewerPressure, ToolProposalBlock } from "../chat/model";
import { useSentenceTts } from "./useSentenceTts";
import {
  MAX_VOICE_RECORDING_SECONDS,
  shouldTriggerHandsFreeLock,
  useVoiceRecorder,
} from "./useVoiceRecorder";
import "./voice.css";

export interface VoiceCallPodExhibit {
  type: "table" | "chart" | "code_block" | string;
  title: string;
  summary?: string;
  columns?: string[];
  rows?: string[][];
  verdict?: string;
  unit?: string;
  points?: Array<{ label: string; value: number; delta?: string } | [string, number, ...unknown[]]>;
  language?: string;
  lines?: Array<{ no?: number | null; code: string; annotation?: string }>;
}

export interface VoiceMockCheckpoint {
  sessionId?: number;
  elapsedSeconds: number;
  pausedAt: number;
  lastConfirmedTurnId?: number | null;
  packId?: string;
  pressure: InterviewerPressure;
  status: "active" | "paused" | "expired_24h";
}

export interface VoiceMockCalibrationItem {
  order_no: number;
  title: string;
  raw_transcript: string;
  transcript: string;
  corrections?: AsrHotwordCorrection[];
  assisted?: boolean;
  is_major_edit?: boolean;
  edit_reason?: string;
}

export interface VoiceMockBattleReport {
  exam_id: number;
  session_id: number;
  jd_match?: { score_pct?: number; summary?: string };
  block_breakdown?: Array<{ block_id: string; title: string; turns: number }>;
  calibration_results?: Array<{ order_no: number; title: string; assisted?: boolean; score: number; max_points: number; verdict: string }>;
  habit_hits?: Array<{ habit_id: string; title_zh?: string; quote: string }>;
  scripts_90s?: Array<{ title: string; script: string }>;
  cost_summary?: { total_cost_cny: number; llm_cost_cny: number; asr_cost_cny: number; tts_cost_cny: number };
  retest_batch_proposal?: ToolProposalBlock | null;
}

export interface VoiceCallPodProps {
  sessionId?: number;
  voiceMockEnabled?: boolean;
  defaultDurationMinutes?: number;
  pressure?: InterviewerPressure;
  packId?: string;
  packCapabilities?: { case_exhibit?: boolean; repo_scan?: boolean };
  exhibit?: VoiceCallPodExhibit | null;
  interviewerText?: string;
  interviewerTurnId?: number | null;
  interviewerStreaming?: boolean;
  busy?: boolean;
  english?: boolean;
  onSendTranscript?: (
    text: string,
    meta?: { rawTranscript?: string; corrections?: AsrHotwordCorrection[] },
  ) => Promise<unknown> | void;
  onStuck?: () => void;
  onFinish?: () => void;
  onClose?: () => void;
  onSaveCheckpoint?: (checkpoint: VoiceMockCheckpoint) => void;
  onReportReady?: (report: VoiceMockBattleReport) => void;
}

type CallPhase = "ready" | "active" | "paused" | "expired_24h";

const EXPIRE_24H_MS = 24 * 60 * 60 * 1000;
const HOLD_THRESHOLD_MS = 240;

function formatMmSs(sec: number): string {
  const whole = Math.max(0, Math.floor(sec));
  const mm = String(Math.floor(whole / 60)).padStart(2, "0");
  const ss = String(whole % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

function readCheckpoint(storageKey: string): VoiceMockCheckpoint | null {
  try {
    const raw = localStorage.getItem(storageKey);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as VoiceMockCheckpoint;
    if (typeof parsed?.pausedAt !== "number") return null;
    return parsed;
  } catch {
    return null;
  }
}

function writeCheckpoint(storageKey: string, cp: VoiceMockCheckpoint | null): void {
  try {
    if (!cp) localStorage.removeItem(storageKey);
    else localStorage.setItem(storageKey, JSON.stringify(cp));
  } catch {
    /* ignore storage quota or private mode failures */
  }
}

export function VoiceCallPod({
  sessionId,
  voiceMockEnabled = false,
  defaultDurationMinutes = 30,
  pressure = "realistic",
  packId,
  packCapabilities,
  exhibit = null,
  interviewerText = "",
  interviewerTurnId = null,
  interviewerStreaming = false,
  busy = false,
  english = false,
  onSendTranscript,
  onStuck,
  onFinish,
  onClose,
  onSaveCheckpoint,
  onReportReady,
}: VoiceCallPodProps) {
  const label = (zh: string, en: string) => (english ? en : zh);
  const checkpointKey = workspaceStorageKey(`cp-voice-mock-checkpoint:${sessionId ?? "new"}`);
  const speed = pressure === "stress" ? 1.12 : 1.0;

  const initialCp = readCheckpoint(checkpointKey);
  const initialExpired =
    initialCp != null && Date.now() - initialCp.pausedAt > EXPIRE_24H_MS;

  const [callPhase, setCallPhase] = useState<CallPhase>(
    initialExpired ? "expired_24h" : initialCp?.status === "paused" ? "paused" : "ready",
  );
  const [elapsedSeconds, setElapsedSeconds] = useState<number>(initialCp?.elapsedSeconds ?? 0);
  const [subtitlesRevealed, setSubtitlesRevealed] = useState<boolean>(false);
  const [exhibitCollapsed, setExhibitCollapsed] = useState<boolean>(false);
  const [reviewBeforeSend, setReviewBeforeSend] = useState<boolean>(false);
  const [mutedVoiceOut, setMutedVoiceOut] = useState<boolean>(false);
  const [draftReview, setDraftReview] = useState<{
    text: string;
    rawTranscript?: string;
    corrections: AsrHotwordCorrection[];
  } | null>(null);
  const [managedSessionId, setManagedSessionId] = useState<number | undefined>(sessionId);
  const [managedDurationMin, setManagedDurationMin] = useState<number>(defaultDurationMinutes);
  const [managedInterviewerText, setManagedInterviewerText] = useState<string>(interviewerText);
  const [managedExhibit, setManagedExhibit] = useState<VoiceCallPodExhibit | null>(exhibit);
  const [managedBusy, setManagedBusy] = useState<boolean>(false);
  const [quotaBlock, setQuotaBlock] = useState<{ message: string; ui_navigate?: string } | null>(null);
  const [stuckHint, setStuckHint] = useState<string>("");
  const [confirmItems, setConfirmItems] = useState<VoiceMockCalibrationItem[] | null>(null);
  const [battleReport, setBattleReport] = useState<VoiceMockBattleReport | null>(null);

  const effectiveInterviewerText = voiceMockEnabled ? managedInterviewerText || interviewerText : interviewerText;
  const effectiveExhibit = voiceMockEnabled ? managedExhibit ?? exhibit : exhibit;
  const effectiveBusy = busy || managedBusy;
  const activeSid = managedSessionId ?? sessionId;
  const activeSidRef = useRef<number | undefined>(activeSid);
  activeSidRef.current = activeSid;

  const tts = useSentenceTts({ speed });
  const callPhaseRef = useRef<CallPhase>(callPhase);
  callPhaseRef.current = callPhase;
  const elapsedRef = useRef<number>(elapsedSeconds);
  elapsedRef.current = elapsedSeconds;
  const reviewBeforeSendRef = useRef<boolean>(reviewBeforeSend);
  reviewBeforeSendRef.current = reviewBeforeSend;
  const onSendRef = useRef(onSendTranscript);
  onSendRef.current = onSendTranscript;
  const onSaveCheckpointRef = useRef(onSaveCheckpoint);
  onSaveCheckpointRef.current = onSaveCheckpoint;
  const lastTurnKeyRef = useRef<string>("");
  const startYRef = useRef<number>(0);
  const pointerDownAtRef = useRef<number>(0);
  const holdModeRef = useRef<boolean>(false);

  const recorder = useVoiceRecorder({
    maxSeconds: MAX_VOICE_RECORDING_SECONDS,
    english,
    onTranscript: async (text, meta) => {
      if (reviewBeforeSendRef.current) {
        setDraftReview({
          text,
          rawTranscript: meta?.rawTranscript,
          corrections: meta?.corrections ?? [],
        });
        return;
      }
      const sidNow = activeSidRef.current;
      if (voiceMockEnabled && sidNow) {
        setManagedBusy(true);
        try {
          const turnRes = (await api.post(`/voice-mock/${sidNow}/turn`, {
            transcript: text,
            raw_transcript: meta?.rawTranscript ?? text,
            corrections: meta?.corrections ?? [],
            elapsed_seconds: elapsedRef.current,
          })) as { interviewer_text?: string; exhibit?: VoiceCallPodExhibit | null };
          if (turnRes.interviewer_text) setManagedInterviewerText(turnRes.interviewer_text);
          if (turnRes.exhibit !== undefined) setManagedExhibit(turnRes.exhibit ?? null);
        } finally {
          setManagedBusy(false);
        }
      }
      void onSendRef.current?.(text, {
        rawTranscript: meta?.rawTranscript,
        corrections: meta?.corrections,
      });
    },
  });

  // Auto-expand subtitles when TTS degrades to browser speechSynthesis (Spec §7.2)
  useEffect(() => {
    if (tts.state.degradedToBrowser) {
      setSubtitlesRevealed(true);
    }
  }, [tts.state.degradedToBrowser]);

  // Interview clock runs only while callPhase === "active"
  useEffect(() => {
    if (callPhase !== "active") return;
    const timer = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [callPhase]);

  // Stream interviewer snapshots sentence-by-sentence to TTS when active and unmuted
  useEffect(() => {
    if (callPhase !== "active" || mutedVoiceOut || !effectiveInterviewerText.trim()) return;
    const turnKey = `${interviewerTurnId ?? "live"}`;
    if (lastTurnKeyRef.current !== turnKey) {
      lastTurnKeyRef.current = turnKey;
      tts.bargeInStop();
    }
    tts.feedSnapshot(effectiveInterviewerText, { final: !interviewerStreaming });
  }, [
    callPhase,
    mutedVoiceOut,
    effectiveInterviewerText,
    interviewerTurnId,
    interviewerStreaming,
    tts,
  ]);

  const pauseAndSaveCheckpoint = useCallback(() => {
    if (callPhaseRef.current !== "active") return;
    tts.bargeInStop();
    if (recorder.phase === "recording" || recorder.phase === "cancelling") {
      recorder.cancelRecording();
    }
    const cp: VoiceMockCheckpoint = {
      sessionId,
      elapsedSeconds: elapsedRef.current,
      pausedAt: Date.now(),
      lastConfirmedTurnId: interviewerTurnId,
      packId,
      pressure,
      status: "paused",
    };
    writeCheckpoint(checkpointKey, cp);
    onSaveCheckpointRef.current?.(cp);
    if (voiceMockEnabled && activeSid) {
      void api.post(`/voice-mock/${activeSid}/pause`, { elapsed_seconds: elapsedRef.current }).catch(() => {});
    }
    setCallPhase("paused");
  }, [activeSid, checkpointKey, interviewerTurnId, packId, pressure, recorder, sessionId, tts, voiceMockEnabled]);

  // Pause & persist checkpoint on visibilitychange hidden or offline
  useEffect(() => {
    if (typeof document === "undefined" || typeof window === "undefined") return;
    const onVis = () => {
      if (document.visibilityState === "hidden") {
        pauseAndSaveCheckpoint();
      }
    };
    const onOffline = () => {
      pauseAndSaveCheckpoint();
    };
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("offline", onOffline);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("offline", onOffline);
    };
  }, [pauseAndSaveCheckpoint]);

  async function handleStartOrResume() {
    tts.unlockAudio();
    if (voiceMockEnabled) {
      setManagedBusy(true);
      setQuotaBlock(null);
      try {
        if (callPhase === "paused" && activeSid) {
          const res = (await api.post(`/voice-mock/${activeSid}/resume`, {})) as {
            auto_finished?: boolean;
            battle_report?: VoiceMockBattleReport;
          };
          if (res.auto_finished && res.battle_report) {
            setBattleReport(res.battle_report);
            onReportReady?.(res.battle_report);
            setCallPhase("ready");
            return;
          }
        } else {
          const res = (await api.post("/voice-mock/start", {
            session_id: activeSid ?? null,
            duration_minutes: managedDurationMin,
            pressure: pressure === "stress" ? "realistic" : "normal",
          })) as {
            ok?: boolean;
            error_code?: string;
            message?: string;
            ui_navigate?: string;
            session_id?: number;
            duration_minutes?: number;
            interviewer_text?: string;
            exhibit?: VoiceCallPodExhibit | null;
          };
          if (res.ok === false && res.error_code === "DAILY_MOCK_LIMIT_REACHED") {
            setQuotaBlock({ message: res.message || label("今日模拟次数已达上限，请配置 BYOK 密钥。", "Daily mock limit reached."), ui_navigate: res.ui_navigate });
            return;
          }
          if (res.session_id) setManagedSessionId(res.session_id);
          if (res.duration_minutes) setManagedDurationMin(res.duration_minutes);
          if (res.interviewer_text) setManagedInterviewerText(res.interviewer_text);
          if (res.exhibit !== undefined) setManagedExhibit(res.exhibit ?? null);
        }
      } finally {
        setManagedBusy(false);
      }
    }
    const activeCp: VoiceMockCheckpoint = {
      sessionId: activeSid,
      elapsedSeconds,
      pausedAt: Date.now(),
      lastConfirmedTurnId: interviewerTurnId,
      packId,
      pressure,
      status: "active",
    };
    writeCheckpoint(checkpointKey, activeCp);
    onSaveCheckpoint?.(activeCp);
    setCallPhase("active");
  }

  function handleMicPointerDown(event: PointerEvent<HTMLButtonElement>) {
    if (busy || callPhase !== "active" || recorder.phase === "transcribing") return;
    tts.bargeInStop();
    if (recorder.phase === "recording" || recorder.phase === "cancelling") {
      recorder.stopAndTranscribe();
      return;
    }
    event.preventDefault();
    try {
      event.currentTarget.setPointerCapture?.(event.pointerId);
    } catch {
      /* ignore in headless tests */
    }
    startYRef.current = event.clientY;
    pointerDownAtRef.current = Date.now();
    holdModeRef.current = true;
    void recorder.startRecording();
  }

  function handleMicPointerMove(event: PointerEvent<HTMLButtonElement>) {
    if (!holdModeRef.current || recorder.phase !== "recording") return;
    const deltaY = startYRef.current - event.clientY;
    if (shouldTriggerHandsFreeLock(deltaY) && !recorder.locked) {
      recorder.lockHandsFree();
    }
  }

  function handleMicPointerUp() {
    if (!holdModeRef.current) return;
    holdModeRef.current = false;
    if (recorder.locked) return;
    const heldMs = Date.now() - pointerDownAtRef.current;
    if (heldMs >= HOLD_THRESHOLD_MS) {
      recorder.stopAndTranscribe();
    }
  }

  async function handleFinishCall() {
    tts.bargeInStop();
    if (recorder.phase === "recording" || recorder.phase === "cancelling") {
      recorder.cancelRecording();
    }
    writeCheckpoint(checkpointKey, null);
    if (voiceMockEnabled && activeSid) {
      setManagedBusy(true);
      try {
        const res = (await api.post(`/voice-mock/${activeSid}/finish`, {})) as {
          calibration_questions?: VoiceMockCalibrationItem[];
        };
        setConfirmItems(res.calibration_questions ?? []);
      } finally {
        setManagedBusy(false);
      }
      return;
    }
    onFinish?.();
  }

  async function handleSubmitConfirmTranscript() {
    if (!activeSid || !confirmItems) return;
    setManagedBusy(true);
    try {
      const res = (await api.post(`/voice-mock/${activeSid}/confirm-transcript`, {
        confirmations: confirmItems.map((it) => ({
          order_no: it.order_no,
          transcript: it.transcript,
          is_major_edit: Boolean(it.is_major_edit),
          edit_reason: it.edit_reason || "",
        })),
      })) as { battle_report?: VoiceMockBattleReport };
      setConfirmItems(null);
      if (res.battle_report) {
        setBattleReport(res.battle_report);
        onReportReady?.(res.battle_report);
        setCallPhase("ready");
        return;
      }
      onFinish?.();
    } finally {
      setManagedBusy(false);
    }
  }

  function handleClosePod() {
    if (callPhase === "active") {
      pauseAndSaveCheckpoint();
    } else {
      tts.bargeInStop();
    }
    onClose?.();
  }

  const canProjectExhibit =
    effectiveExhibit != null &&
    (packCapabilities?.case_exhibit !== false ||
      effectiveExhibit.type === "code_block" ||
      effectiveExhibit.type === "chart" ||
      effectiveExhibit.type === "table");

  const subtitlesBlurred = !subtitlesRevealed;
  const isRecording = recorder.phase === "recording" || recorder.phase === "cancelling";

  async function handleStuckClick() {
    tts.bargeInStop();
    if (voiceMockEnabled && activeSid) {
      setManagedBusy(true);
      try {
        const res = (await api.post(`/voice-mock/${activeSid}/stuck`, {})) as { hint?: string };
        if (res.hint) setStuckHint(res.hint);
      } finally {
        setManagedBusy(false);
      }
      return;
    }
    onStuck?.();
  }

  async function handleExtendCall() {
    if (!voiceMockEnabled || !activeSid) return;
    setManagedBusy(true);
    try {
      const res = (await api.post(`/voice-mock/${activeSid}/extend`, {})) as { duration_minutes?: number };
      if (res.duration_minutes) setManagedDurationMin(res.duration_minutes);
    } finally {
      setManagedBusy(false);
    }
  }

  return (
    <div
      className="cp-voice-pod"
      role="dialog"
      aria-modal="true"
      aria-label={label("语音模拟面试通话舱", "Voice Mock Interview Call Pod")}
      data-testid="voice-call-pod"
    >
      <header className="cp-voice-pod__header">
        <div className="cp-voice-pod__status-group">
          <span className="cp-voice-pod__live-dot" data-phase={callPhase} aria-hidden="true" />
          <span className="cp-voice-pod__clock cp-tabular" data-testid="voice-pod-clock">
            {formatMmSs(elapsedSeconds)}
          </span>
          <span className="cp-voice-pod__pill" data-testid="voice-pod-speed-badge">
            {`${pressure === "stress" ? label("高压", "Stress") : label("常速", "Normal")} · ${speed.toFixed(2).replace(/\.00$/, ".0")}x`}
          </span>
        </div>

        <div className="cp-voice-pod__header-actions">
          <button
            type="button"
            className={`cp-voice-pod__toggle${reviewBeforeSend ? " is-active" : ""}`}
            aria-pressed={reviewBeforeSend}
            data-testid="voice-pod-review-toggle"
            onClick={() => setReviewBeforeSend((v) => !v)}
          >
            {label("先看转写再发送", "Review before send")}
          </button>
          <button
            type="button"
            className="cp-voice-pod__icon-btn"
            aria-label={mutedVoiceOut ? label("开启考官语音", "Unmute interviewer") : label("静音考官", "Mute interviewer")}
            onClick={() => {
              if (!mutedVoiceOut) tts.bargeInStop();
              setMutedVoiceOut((v) => !v);
            }}
          >
            {mutedVoiceOut ? <VolumeX size={16} /> : <Volume2 size={16} />}
          </button>
          {onClose && (
            <button
              type="button"
              className="cp-voice-pod__icon-btn"
              aria-label={label("收起通话舱", "Close call pod")}
              data-testid="voice-pod-close-btn"
              onClick={handleClosePod}
            >
              <X size={16} />
            </button>
          )}
        </div>
      </header>

      <main className="cp-voice-pod__stage">
        {canProjectExhibit && effectiveExhibit && (
          <section
            className="cp-voice-pod__exhibit"
            data-testid="voice-pod-exhibit-card"
            aria-label={effectiveExhibit.title}
          >
            <div className="cp-voice-pod__exhibit-head">
              <strong>{effectiveExhibit.title}</strong>
              <button
                type="button"
                className="cp-voice-pod__mini-link"
                onClick={() => setExhibitCollapsed((v) => !v)}
              >
                {exhibitCollapsed ? label("展开资料", "Expand") : label("收起", "Collapse")}
              </button>
            </div>
            {!exhibitCollapsed && (
              <div className="cp-voice-pod__exhibit-body">
                {effectiveExhibit.summary && <p className="cp-voice-pod__exhibit-summary">{effectiveExhibit.summary}</p>}
                {effectiveExhibit.type === "table" && effectiveExhibit.columns && effectiveExhibit.rows && (
                  <div className="cp-voice-pod__table-scroll">
                    <table className="cp-voice-pod__table">
                      <thead>
                        <tr>
                          {effectiveExhibit.columns.map((col, idx) => (
                            <th key={idx}>{col}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {effectiveExhibit.rows.map((row, rIdx) => (
                          <tr key={rIdx}>
                            {row.map((cell, cIdx) => (
                              <td key={cIdx}>{cell}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {effectiveExhibit.type === "chart" && effectiveExhibit.points && (
                  <ul className="cp-voice-pod__chart-list">
                    {effectiveExhibit.points.map((pt, idx) => {
                      const ptLabel = Array.isArray(pt) ? String(pt[0]) : pt.label;
                      const ptVal = Array.isArray(pt) ? String(pt[1]) : String(pt.value);
                      const ptDelta = !Array.isArray(pt) ? pt.delta : "";
                      return (
                        <li key={idx}>
                          <span>{ptLabel}</span>
                          <strong className="cp-tabular">
                            {ptVal}
                            {effectiveExhibit.unit ? ` ${effectiveExhibit.unit}` : ""}
                          </strong>
                          {ptDelta ? <small>{ptDelta}</small> : null}
                        </li>
                      );
                    })}
                  </ul>
                )}
                {effectiveExhibit.type === "code_block" && effectiveExhibit.lines && (
                  <pre className="cp-voice-pod__code">
                    <code>{effectiveExhibit.lines.map((l) => l.code).join("\n")}</code>
                  </pre>
                )}
              </div>
            )}
          </section>
        )}

        <section className="cp-voice-pod__speaker">
          <div className={`cp-voice-pod__avatar${tts.state.speaking ? " is-speaking" : ""}`}>
            <Sparkles size={24} aria-hidden="true" />
          </div>
          <p className="cp-voice-pod__role-label">
            {tts.state.speaking
              ? label("面试官发问中…", "Interviewer speaking…")
              : interviewerStreaming
                ? label("面试官正在思考…", "Interviewer thinking…")
                : callPhase === "paused"
                  ? label("面试已暂停 · 进度已保存", "Interview paused · progress saved")
                  : callPhase === "expired_24h"
                    ? label("暂停已超过 24 小时，建议结束并出战报", "Paused >24h; finish to generate report")
                    : callPhase === "ready"
                      ? label("戴上耳机，准备开始语音模拟面", "Ready to start voice mock interview")
                      : label("轮到你作答（最长 180 秒）", "Your turn to answer (up to 180s)")}
          </p>

          {tts.state.degradedToBrowser && (
            <span className="cp-voice-pod__degrade-pill" data-testid="voice-pod-degrade-badge">
              {label("已降级为浏览器语音并自动展开字幕", "Degraded to browser voice · subtitles shown")}
            </span>
          )}

          {tts.state.speaking && (
            <button
              type="button"
              className="cp-voice-pod__bargein-btn"
              data-testid="voice-pod-bargein-btn"
              onClick={() => tts.bargeInStop()}
            >
              {label("打断发言", "Interrupt")}
            </button>
          )}
        </section>

        <section
          className={`cp-voice-pod__subtitle${subtitlesBlurred ? " is-blurred" : ""}`}
          data-testid="voice-pod-subtitle-box"
          data-blurred={subtitlesBlurred ? "true" : "false"}
          role="button"
          tabIndex={0}
          aria-label={subtitlesBlurred ? label("盲听字幕已模糊，点击展开", "Blind mode blurred, tap to reveal") : label("点击恢复盲听模糊", "Tap to re-blur subtitles")}
          onClick={() => setSubtitlesRevealed((v) => !v)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              setSubtitlesRevealed((v) => !v);
            }
          }}
        >
          <div className="cp-voice-pod__subtitle-bar">
            <span>{subtitlesBlurred ? label("盲听模式 · 点按展开字幕", "Blind mode · tap to reveal") : label("字幕已展开 · 点按恢复盲听", "Subtitles visible · tap to blur")}</span>
          </div>
          <p className="cp-voice-pod__subtitle-text">
            {effectiveInterviewerText.trim() ||
              label("开始后，面试官的提问将以实时字幕在此显示。", "Interviewer prompts will appear here.")}
          </p>
        </section>

        {quotaBlock && (
          <section className="cp-voice-pod__feedback" data-testid="voice-pod-quota-banner" role="alert">
            <span>{quotaBlock.message}</span>
            {quotaBlock.ui_navigate && (
              <a href={quotaBlock.ui_navigate}>{label("前往配置 BYOK 模型密钥", "Configure BYOK")}</a>
            )}
          </section>
        )}

        {stuckHint && (
          <section className="cp-voice-pod__feedback" data-testid="voice-pod-stuck-hint" role="status">
            <span>{stuckHint}</span>
          </section>
        )}

        {confirmItems && (
          <section className="cp-voice-pod__review-tray" data-testid="voice-pod-confirm-panel">
            <h4>{label("30秒标尺题转写核对（确认后正式评分）", "Confirm calibration transcripts before grading")}</h4>
            {confirmItems.map((it, idx) => (
              <div key={it.order_no} style={{ marginBottom: "0.75rem" }}>
                <p>
                  <strong>Q{it.order_no}: {it.title}</strong>
                  {it.assisted ? <span> · {label("已用卡住提示（仅点评不改能力分）", "Assisted")}</span> : null}
                </p>
                {it.corrections && it.corrections.length > 0 && (
                  <div className="cp-voice-pod__corrections">
                    {it.corrections.map((c, ci) => (
                      <span key={ci} className="cp-voice-pod__corr-chip">{c.raw} → {c.replaced}</span>
                    ))}
                  </div>
                )}
                <textarea
                  rows={2}
                  data-testid={`voice-pod-confirm-input-${it.order_no}`}
                  value={it.transcript}
                  onChange={(e) => {
                    const nextVal = e.target.value;
                    setConfirmItems((prev) =>
                      prev ? prev.map((row, rIdx) => (rIdx === idx ? { ...row, transcript: nextVal } : row)) : prev,
                    );
                  }}
                />
              </div>
            ))}
            <div className="cp-voice-pod__review-actions">
              <button
                type="button"
                className="cp-voice-pod__primary-btn"
                data-testid="voice-pod-confirm-submit-btn"
                disabled={effectiveBusy}
                onClick={handleSubmitConfirmTranscript}
              >
                <span>{label("确认无误并生成战报", "Confirm & generate report")}</span>
              </button>
            </div>
          </section>
        )}

        {battleReport && (
          <section className="cp-voice-pod__review-tray" data-testid="voice-pod-battle-report">
            <h4>
              {label("语音模考战报", "Voice Mock Battle Report")}
              {battleReport.jd_match?.score_pct != null ? ` · ${battleReport.jd_match.score_pct}%` : ""}
            </h4>
            {battleReport.jd_match?.summary && <p>{battleReport.jd_match.summary}</p>}
            {battleReport.habit_hits && battleReport.habit_hits.length > 0 && (
              <ul>
                {battleReport.habit_hits.map((h, i) => (
                  <li key={i}>{h.title_zh || h.habit_id}：{h.quote}</li>
                ))}
              </ul>
            )}
            {battleReport.scripts_90s && battleReport.scripts_90s.length > 0 && (
              <div>
                {battleReport.scripts_90s.map((sc, i) => (
                  <p key={i}><strong>{sc.title}</strong>：{sc.script}</p>
                ))}
              </div>
            )}
            {battleReport.cost_summary && (
              <div data-testid="voice-pod-cost-summary">
                <span>
                  {label("本次真实成本", "Actual Cost")}: ¥{battleReport.cost_summary.total_cost_cny}
                  {" "}（LLM ¥{battleReport.cost_summary.llm_cost_cny} / ASR ¥{battleReport.cost_summary.asr_cost_cny} / TTS ¥{battleReport.cost_summary.tts_cost_cny}）
                </span>
              </div>
            )}
            {battleReport.retest_batch_proposal && (
              <div data-testid="voice-pod-retest-card">
                <PolicyDecisionCard proposal={battleReport.retest_batch_proposal} />
              </div>
            )}
          </section>
        )}

        {draftReview && (
          <section className="cp-voice-pod__review-tray" data-testid="voice-pod-review-tray">
            {draftReview.corrections.length > 0 && (
              <div className="cp-voice-pod__corrections">
                {draftReview.corrections.map((c, idx) => (
                  <span key={idx} className="cp-voice-pod__corr-chip">
                    {c.raw} → {c.replaced}
                  </span>
                ))}
              </div>
            )}
            <textarea
              data-testid="voice-pod-review-textarea"
              rows={3}
              value={draftReview.text}
              onChange={(e) => setDraftReview({ ...draftReview, text: e.target.value })}
            />
            <div className="cp-voice-pod__review-actions">
              <button
                type="button"
                className="cp-voice-pod__action-btn"
                onClick={() => setDraftReview(null)}
              >
                {label("重录", "Re-record")}
              </button>
              <button
                type="button"
                className="cp-voice-pod__primary-btn"
                data-testid="voice-pod-confirm-send-btn"
                disabled={!draftReview.text.trim() || effectiveBusy}
                onClick={() => {
                  const payload = draftReview;
                  setDraftReview(null);
                  void onSendTranscript?.(payload.text.trim(), {
                    rawTranscript: payload.rawTranscript,
                    corrections: payload.corrections,
                  });
                }}
              >
                <Send size={14} aria-hidden="true" />
                <span>{label("确认发送", "Send transcript")}</span>
              </button>
            </div>
          </section>
        )}

        {(recorder.error || recorder.notice) && (
          <div className="cp-voice-pod__feedback" role="status">
            <span>{recorder.error || recorder.notice}</span>
          </div>
        )}
      </main>

      <footer className="cp-voice-pod__footer">
        {callPhase === "ready" ? (
          <div className="cp-voice-pod__footer-row">
            {voiceMockEnabled && (
              <div className="cp-voice-pod__duration-group" role="group" aria-label={label("面试时长", "Duration")}>
                {[15, 30, 45].map((mins) => (
                  <button
                    key={mins}
                    type="button"
                    className={`cp-voice-pod__toggle${managedDurationMin === mins ? " is-active" : ""}`}
                    data-testid={`voice-pod-duration-${mins}`}
                    onClick={() => setManagedDurationMin(mins)}
                  >
                    {mins}m
                  </button>
                ))}
              </div>
            )}
            <button
              type="button"
              className="cp-voice-pod__primary-btn is-large"
              data-testid="voice-pod-start-btn"
              onClick={handleStartOrResume}
            >
              <Play size={16} aria-hidden="true" />
              <span>{label("开始语音面试", "Start voice interview")}</span>
            </button>
          </div>
        ) : callPhase === "paused" ? (
          <div className="cp-voice-pod__footer-row">
            <button
              type="button"
              className="cp-voice-pod__primary-btn is-large"
              data-testid="voice-pod-resume-btn"
              onClick={handleStartOrResume}
            >
              <Play size={16} aria-hidden="true" />
              <span>{label("继续面试", "Resume interview")}</span>
            </button>
            <button
              type="button"
              className="cp-voice-pod__danger-btn"
              data-testid="voice-pod-finish-btn"
              onClick={handleFinishCall}
            >
              {label("结束并出战报", "Finish & report")}
            </button>
          </div>
        ) : callPhase === "expired_24h" ? (
          <button
            type="button"
            className="cp-voice-pod__danger-btn is-large"
            data-testid="voice-pod-finish-btn"
            onClick={handleFinishCall}
          >
            {label("结束并出战报", "Finish & report")}
          </button>
        ) : (
          <>
            {isRecording && (
              <div className="cp-voice-pod__rec-strip" role="status">
                <span className="cp-voice-rec-dot" aria-hidden="true" />
                <span className="cp-tabular">
                  {formatMmSs(recorder.elapsedSeconds)} / 03:00
                </span>
                <span>
                  {recorder.locked
                    ? label("已锁定免提 · 点击「说完」发送", "Hands-free locked")
                    : label("按住说 · 上滑锁定免提", "Hold · slide up to lock")}
                </span>
                {!recorder.locked && (
                  <button
                    type="button"
                    className="cp-voice-mini-btn"
                    data-testid="voice-pod-lock-btn"
                    onClick={() => recorder.lockHandsFree()}
                  >
                    <Lock size={11} aria-hidden="true" />
                    <span>{label("锁定免提", "Lock")}</span>
                  </button>
                )}
                <button
                  type="button"
                  className="cp-voice-mini-btn is-stop"
                  data-testid="voice-pod-send-btn"
                  onClick={() => recorder.stopAndTranscribe()}
                >
                  <Square size={11} aria-hidden="true" />
                  <span>{label("说完", "Done")}</span>
                </button>
                <button
                  type="button"
                  className="cp-voice-mini-btn is-cancel"
                  data-testid="voice-pod-cancel-btn"
                  onClick={() => recorder.cancelRecording()}
                >
                  <X size={12} aria-hidden="true" />
                </button>
              </div>
            )}

            <div className="cp-voice-pod__footer-row">
              <button
                type="button"
                className="cp-voice-pod__action-btn"
                data-testid="voice-pod-stuck-btn"
                disabled={effectiveBusy}
                onClick={handleStuckClick}
              >
                {label("我卡住了", "I'm stuck")}
              </button>

              {voiceMockEnabled && (
                <button
                  type="button"
                  className="cp-voice-pod__action-btn"
                  data-testid="voice-pod-extend-btn"
                  disabled={effectiveBusy}
                  onClick={handleExtendCall}
                >
                  {label(`加面 10 分钟 (${managedDurationMin}m)`, `Extend +10m (${managedDurationMin}m)`)}
                </button>
              )}

              <button
                type="button"
                className={`cp-voice-pod__mic-btn${isRecording ? " is-recording" : ""}`}
                data-testid="voice-pod-mic-btn"
                disabled={effectiveBusy || recorder.phase === "transcribing"}
                onPointerDown={handleMicPointerDown}
                onPointerMove={handleMicPointerMove}
                onPointerUp={handleMicPointerUp}
                onPointerCancel={() => recorder.cancelRecording()}
              >
                <Mic size={20} aria-hidden="true" />
                <span>
                  {recorder.phase === "transcribing"
                    ? label("转写中…", "Transcribing…")
                    : isRecording
                      ? label("点击说完", "Tap to send")
                      : label("按住说话", "Hold to speak")}
                </span>
              </button>

              <button
                type="button"
                className="cp-voice-pod__action-btn"
                aria-label={label("暂停面试", "Pause interview")}
                data-testid="voice-pod-pause-btn"
                onClick={pauseAndSaveCheckpoint}
              >
                <Pause size={14} aria-hidden="true" />
              </button>

              <button
                type="button"
                className="cp-voice-pod__danger-btn"
                data-testid="voice-pod-finish-btn"
                onClick={handleFinishCall}
              >
                {label("结束并出战报", "Finish")}
              </button>
            </div>
          </>
        )}
      </footer>
    </div>
  );
}

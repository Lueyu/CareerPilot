import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type AsrHotwordCorrection, type AsrTranscribeResult } from "../../api/client";
import { getLocale } from "../../i18n";
import { isSpeechSupported, useSpeechRecognition } from "../../lib/speech";

export type VoiceRecorderPhase =
  | "idle"
  | "recording"
  | "cancelling"
  | "transcribing"
  | "fallback_listening"
  | "error";

export const MAX_VOICE_RECORDING_SECONDS = 180;
export const VOICE_OPUS_BITRATE = 24_000;
export const HANDS_FREE_LOCK_THRESHOLD_PX = 48;

export function shouldTriggerHandsFreeLock(deltaY: number): boolean {
  return deltaY >= HANDS_FREE_LOCK_THRESHOLD_PX;
}

export interface VoiceTranscriptMeta {
  provider: string;
  model?: string;
  rawTranscript?: string;
  corrections?: AsrHotwordCorrection[];
}

export interface VoiceRecorderOptions {
  maxSeconds?: number;
  onTranscript: (text: string, meta?: VoiceTranscriptMeta) => void;
  english?: boolean;
}

export interface VoiceRecorderHandle {
  phase: VoiceRecorderPhase;
  elapsedSeconds: number;
  maxSeconds: number;
  locked: boolean;
  levels: number[];
  error: string | null;
  notice: string | null;
  canUseBrowserFallback: boolean;
  needsAsrConfig: boolean;
  browserInterim: string;
  lastResult: AsrTranscribeResult | null;
  startRecording: () => Promise<void>;
  stopAndTranscribe: () => void;
  cancelRecording: () => void;
  setCancelling: (next: boolean) => void;
  lockHandsFree: () => void;
  setLocked: (next: boolean) => void;
  startBrowserFallback: () => void;
  stopBrowserFallback: () => void;
  clearFeedback: () => void;
}

const MIME_CANDIDATES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/mp4",
  "audio/ogg;codecs=opus",
];

function pickMimeType(): string {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
    return "";
  }
  for (const candidate of MIME_CANDIDATES) {
    try {
      if (MediaRecorder.isTypeSupported(candidate)) return candidate;
    } catch {
      /* ignore unsupported probe */
    }
  }
  return "";
}

function extensionForMime(mime: string): string {
  const lower = mime.toLowerCase();
  if (lower.includes("mp4") || lower.includes("m4a")) return "m4a";
  if (lower.includes("ogg")) return "ogg";
  if (lower.includes("wav")) return "wav";
  if (lower.includes("mpeg") || lower.includes("mp3")) return "mp3";
  return "webm";
}

const DEFAULT_BARS = [0.18, 0.25, 0.35, 0.22, 0.4, 0.3, 0.24, 0.36, 0.2, 0.28];

export function useVoiceRecorder({
  maxSeconds = 60,
  onTranscript,
  english = false,
}: VoiceRecorderOptions): VoiceRecorderHandle {
  const effectiveMaxSeconds = Math.max(5, Math.min(MAX_VOICE_RECORDING_SECONDS, Math.floor(maxSeconds)));
  const [phase, setPhase] = useState<VoiceRecorderPhase>("idle");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [locked, setLocked] = useState(false);
  const [levels, setLevels] = useState<number[]>(DEFAULT_BARS);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [needsAsrConfig, setNeedsAsrConfig] = useState(false);
  const [lastResult, setLastResult] = useState<AsrTranscribeResult | null>(null);

  const onTranscriptRef = useRef(onTranscript);
  onTranscriptRef.current = onTranscript;
  const phaseRef = useRef<VoiceRecorderPhase>("idle");
  phaseRef.current = phase;

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const cancelledRef = useRef(false);
  const startedAtRef = useRef(0);
  const tickTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  const speechFallback = useSpeechRecognition((delta) => {
    const clean = delta.trim();
    if (clean) {
      onTranscriptRef.current(clean, { provider: "browser_web_speech" });
    }
  });

  useEffect(() => {
    if (speechFallback.listening) {
      setPhase("fallback_listening");
    } else if (phaseRef.current === "fallback_listening") {
      setPhase("idle");
    }
  }, [speechFallback.listening]);

  useEffect(() => {
    if (speechFallback.error) {
      setError(speechFallback.error);
      setPhase("error");
    }
  }, [speechFallback.error]);

  const cleanupMedia = useCallback(() => {
    if (tickTimerRef.current) {
      clearInterval(tickTimerRef.current);
      tickTimerRef.current = null;
    }
    if (rafRef.current != null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    const ctx = audioCtxRef.current;
    audioCtxRef.current = null;
    if (ctx) {
      void ctx.close().catch(() => {});
    }
    const stream = streamRef.current;
    streamRef.current = null;
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          /* ignore track stop error */
        }
      }
    }
    recorderRef.current = null;
    setLevels(DEFAULT_BARS);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      cancelledRef.current = true;
      try {
        if (recorderRef.current && recorderRef.current.state !== "inactive") {
          recorderRef.current.stop();
        }
      } catch {
        /* ignore */
      }
      cleanupMedia();
    };
  }, [cleanupMedia]);

  const uploadAudioBlob = useCallback(
    async (blob: Blob, mimeType: string) => {
      if (!mountedRef.current) return;
      if (!blob || blob.size < 256) {
        setPhase("idle");
        setError(english ? "Recording too short — hold and speak longer." : "录音时间过短，请按住稍长一点说话。");
        return;
      }
      if (blob.size > 5 * 1024 * 1024) {
        setPhase("error");
        setError(english ? "Audio exceeds 5MB limit." : "录音体积超过 5MB 上限，请分段录入。");
        return;
      }
      setPhase("transcribing");
      setError(null);
      setNotice(null);
      setNeedsAsrConfig(false);

      try {
        const ext = extensionForMime(mimeType || blob.type || "audio/webm");
        const form = new FormData();
        form.append("file", blob, `voice-note.${ext}`);
        const locale = getLocale();
        form.append("language", locale === "en" ? "en" : "zh");
        const res = await api.upload<AsrTranscribeResult>("/audio/transcribe", form);
        if (!mountedRef.current) return;
        const text = (res.transcript || res.text || "").trim();
        setLastResult(res);
        if (text) {
          onTranscriptRef.current(text, {
            provider: res.provider,
            model: res.model,
            rawTranscript: res.raw_transcript ?? text,
            corrections: res.corrections ?? [],
          });
          setPhase("idle");
        } else {
          setPhase("idle");
          setNotice(
            english
              ? "No speech recognized. Please speak closer to the mic."
              : "未识别到清晰语音，请靠近麦克风重试。",
          );
        }
      } catch (err) {
        if (!mountedRef.current) return;
        if (
          err instanceof ApiError &&
          (err.status === 503 || err.code === "ASR_UNCONFIGURED")
        ) {
          setNeedsAsrConfig(true);
          setPhase("error");
          setError(
            english
              ? "Cloud ASR is not configured yet. Configure SiliconFlow SenseVoiceSmall in Settings (or use browser speech fallback)."
              : "尚未配置云端语音转写（推荐硅基流动 SenseVoiceSmall），可前往设置填写 API Key，或临时使用浏览器语音识别。",
          );
          return;
        }
        const msg =
          err instanceof ApiError
            ? err.message
            : err instanceof Error
              ? err.message
              : english
                ? "Transcription failed"
                : "语音转写失败，请重试";
        setPhase("error");
        setError(msg);
      }
    },
    [english],
  );

  const stopAndTranscribe = useCallback(() => {
    if (phaseRef.current === "fallback_listening") {
      speechFallback.stop();
      return;
    }
    const rec = recorderRef.current;
    if (!rec || rec.state === "inactive") {
      cleanupMedia();
      setPhase("idle");
      return;
    }
    cancelledRef.current = false;
    setLocked(false);
    try {
      rec.stop();
    } catch {
      cleanupMedia();
      setPhase("idle");
    }
  }, [cleanupMedia, speechFallback]);

  const cancelRecording = useCallback(() => {
    if (phaseRef.current === "fallback_listening") {
      speechFallback.stop();
      setLocked(false);
      setPhase("idle");
      return;
    }
    cancelledRef.current = true;
    setLocked(false);
    const rec = recorderRef.current;
    if (rec && rec.state !== "inactive") {
      try {
        rec.stop();
      } catch {
        /* ignore */
      }
    }
    cleanupMedia();
    setElapsedSeconds(0);
    setPhase("idle");
    setNotice(english ? "Recording cancelled." : "已取消本次录音");
  }, [cleanupMedia, english, speechFallback]);

  const startRecording = useCallback(async () => {
    if (phaseRef.current === "recording" || phaseRef.current === "transcribing") return;
    setError(null);
    setNotice(null);
    setNeedsAsrConfig(false);

    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      if (isSpeechSupported()) {
        speechFallback.start();
        setNotice(
          english
            ? "Using browser speech recognition fallback."
            : "当前环境不支持音频录制，已切换为浏览器语音识别。",
        );
        return;
      }
      setPhase("error");
      setError(
        english
          ? "Microphone recording is unavailable in this browser (HTTPS required)."
          : "当前浏览器无法调用麦克风录音（需 HTTPS 环境并授予麦克风权限）。",
      );
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
      if (!mountedRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }

      streamRef.current = stream;
      chunksRef.current = [];
      cancelledRef.current = false;
      setLocked(false);
      const mimeType = pickMimeType();
      const recOpts: MediaRecorderOptions = mimeType
        ? { mimeType, audioBitsPerSecond: VOICE_OPUS_BITRATE }
        : { audioBitsPerSecond: VOICE_OPUS_BITRATE };
      let recorder: MediaRecorder;
      try {
        recorder = new MediaRecorder(stream, recOpts);
      } catch {
        recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      }
      recorderRef.current = recorder;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          chunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = () => {
        const wasCancelled = cancelledRef.current;
        const blobType = recorder.mimeType || mimeType || "audio/webm";
        const recordedBlob = new Blob(chunksRef.current, { type: blobType });
        chunksRef.current = [];
        cleanupMedia();
        if (!mountedRef.current) return;
        if (wasCancelled) {
          setPhase("idle");
          return;
        }
        void uploadAudioBlob(recordedBlob, blobType);
      };

      recorder.onerror = () => {
        cleanupMedia();
        if (!mountedRef.current) return;
        setPhase("error");
        setError(english ? "Audio recording failed." : "录音过程发生错误，请重试。");
      };

      // Optional live Web Audio waveform visualizer
      try {
        const AudioCtor =
          typeof window !== "undefined"
            ? (window.AudioContext ||
                (window as unknown as { webkitAudioContext?: typeof AudioContext })
                  .webkitAudioContext)
            : undefined;
        if (AudioCtor) {
          const audioCtx = new AudioCtor();
          audioCtxRef.current = audioCtx;
          const source = audioCtx.createMediaStreamSource(stream);
          const analyser = audioCtx.createAnalyser();
          analyser.fftSize = 64;
          source.connect(analyser);
          const data = new Uint8Array(analyser.frequencyBinCount);
          const sample = () => {
            if (!audioCtxRef.current || !mountedRef.current) return;
            analyser.getByteFrequencyData(data);
            const nextBars: number[] = [];
            const step = Math.max(1, Math.floor(data.length / 10));
            for (let i = 0; i < 10; i++) {
              const v = (data[i * step] ?? 0) / 255;
              nextBars.push(Math.max(0.14, Math.min(1, v * 1.35 + 0.14)));
            }
            setLevels(nextBars);
            rafRef.current = requestAnimationFrame(sample);
          };
          rafRef.current = requestAnimationFrame(sample);
        }
      } catch {
        /* Visualizer is best-effort only */
      }

      startedAtRef.current = Date.now();
      setElapsedSeconds(0);
      setPhase("recording");
      recorder.start(250);

      tickTimerRef.current = setInterval(() => {
        const sec = Math.floor((Date.now() - startedAtRef.current) / 1000);
        setElapsedSeconds(sec);
        if (sec >= effectiveMaxSeconds) {
          if (tickTimerRef.current) {
            clearInterval(tickTimerRef.current);
            tickTimerRef.current = null;
          }
          stopAndTranscribe();
        }
      }, 200);
    } catch (err) {
      cleanupMedia();
      if (!mountedRef.current) return;
      const name = err instanceof Error ? err.name : "";
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        setError(
          english
            ? "Microphone permission denied. Please allow access in browser settings."
            : "麦克风权限被拒绝，请在浏览器地址栏允许麦克风访问。",
        );
      } else {
        setError(
          english
            ? "Could not access microphone."
            : "无法启动麦克风，请检查设备连接或浏览器权限。",
        );
      }
      setPhase("error");
    }
  }, [cleanupMedia, effectiveMaxSeconds, english, speechFallback, stopAndTranscribe, uploadAudioBlob]);

  const setCancelling = useCallback((next: boolean) => {
    setPhase((cur) => {
      if (cur !== "recording" && cur !== "cancelling") return cur;
      return next ? "cancelling" : "recording";
    });
  }, []);

  const lockHandsFree = useCallback(() => {
    setLocked(true);
    setPhase((cur) => (cur === "cancelling" ? "recording" : cur));
  }, []);

  const startBrowserFallback = useCallback(() => {
    setError(null);
    setNotice(
      english
        ? "Listening via browser Web Speech API…"
        : "正在使用浏览器内置语音识别（说出后自动填入，不会自动发送）…",
    );
    speechFallback.start();
  }, [english, speechFallback]);

  const stopBrowserFallback = useCallback(() => {
    speechFallback.stop();
  }, [speechFallback]);

  const clearFeedback = useCallback(() => {
    setError(null);
    setNotice(null);
    setNeedsAsrConfig(false);
    setPhase((cur) => (cur === "error" ? "idle" : cur));
  }, []);

  return {
    phase,
    elapsedSeconds,
    maxSeconds: effectiveMaxSeconds,
    locked,
    levels,
    error,
    notice,
    canUseBrowserFallback: isSpeechSupported(),
    needsAsrConfig,
    browserInterim: speechFallback.interim,
    lastResult,
    startRecording,
    stopAndTranscribe,
    cancelRecording,
    setCancelling,
    lockHandsFree,
    setLocked,
    startBrowserFallback,
    stopBrowserFallback,
    clearFeedback,
  };
}

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { PodcastEpisode } from "../api/podcasts";

function safeLength(value: number): number {
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function applyAudioPlaybackRate(audio: HTMLAudioElement | null, rate: number) {
  if (!audio) return;
  audio.defaultPlaybackRate = rate;
  audio.playbackRate = rate;
}

type Source = {
  episode: PodcastEpisode;
  controller: AbortController;
  position: number;
  url?: string;
  wantsPlay: boolean;
  lastSaved: number;
  started: boolean;
  fetching: boolean;
};

type AudioOptions = {
  load: (id: number, signal: AbortSignal) => Promise<Blob>;
  regenerate?: (id: number, signal: AbortSignal) => Promise<Blob>;
  onRegenerated?: (id: number) => void;
  progress: (id: number, position: number, flush: boolean) => void;
  ended: () => void;
};

export function usePodcastAudio(options: AudioOptions) {
  const element = useRef<HTMLAudioElement>(null);
  const active = useRef<Source | null>(null);
  const callbacks = useRef(options);
  const [episode, setEpisode] = useState<PodcastEpisode>();
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const durationRef = useRef(0);
  const [playing, setPlaying] = useState(false);
  const [playbackRate, setPlaybackRateState] = useState(1.0);
  const playbackRateRef = useRef(1.0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  useLayoutEffect(() => {
    callbacks.current = options;
  }, [options]);

  function setPlaybackRate(next: number) {
    if (!Number.isFinite(next)) return;
    const clamped = Number(Math.min(2.0, Math.max(0.75, next)).toFixed(2));
    playbackRateRef.current = clamped;
    setPlaybackRateState(clamped);
    applyAudioPlaybackRate(element.current, clamped);
  }

  const checkpoint = useCallback((flush: boolean) => {
    const audio = element.current;
    const source = active.current;
    if (!source?.url || !source.started || !audio || audio.ended) return;
    const now = Math.floor(audio.currentTime);
    if (flush || Math.abs(now - source.lastSaved) >= 3) {
      source.lastSaved = now;
      callbacks.current.progress(source.episode.id, now, flush);
    }
  }, []);

  const dispose = useCallback(() => {
    const source = active.current;
    active.current = null;
    source?.controller.abort();
    const audio = element.current;
    if (audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      applyAudioPlaybackRate(audio, playbackRateRef.current);
    }
    if (source?.url) URL.revokeObjectURL(source.url);
  }, []);

  function reset() {
    dispose();
    durationRef.current = 0;
    setEpisode(undefined);
    setPosition(0);
    setDuration(0);
    setPlaying(false);
    setLoading(false);
    setError("");
  }

  function playSource(source: Source) {
    if (!source.url || !element.current || active.current !== source) return;
    setError("");
    applyAudioPlaybackRate(element.current, playbackRateRef.current);
    void element.current.play().catch((error) => {
      if (active.current !== source || error?.name === "AbortError") return;
      source.wantsPlay = false;
      setPlaying(false);
      setError(error?.name === "NotAllowedError" ? "点播放继续收听" : "音频无法播放，请重试");
    });
  }

  async function fetchSource(source: Source) {
    if (source.fetching) return;
    source.fetching = true;
    setLoading(true);
    setError("");
    try {
      let blob: Blob;
      if (source.episode.audio_expired && callbacks.current.regenerate) {
        blob = await callbacks.current.regenerate(source.episode.id, source.controller.signal);
        callbacks.current.onRegenerated?.(source.episode.id);
      } else {
        try {
          blob = await callbacks.current.load(source.episode.id, source.controller.signal);
        } catch (loadErr) {
          const errObj =
            loadErr && typeof loadErr === "object"
              ? (loadErr as { status?: number; code?: string })
              : null;
          const isExpired =
            errObj?.status === 410 || errObj?.code === "PODCAST_AUDIO_EXPIRED";
          if (isExpired && callbacks.current.regenerate) {
            blob = await callbacks.current.regenerate(source.episode.id, source.controller.signal);
            callbacks.current.onRegenerated?.(source.episode.id);
          } else {
            throw loadErr;
          }
        }
      }
      if (source.controller.signal.aborted || active.current !== source || !element.current) return;
      if (!blob.size) throw new Error("节目音频为空");
      source.url = URL.createObjectURL(blob);
      element.current.src = source.url;
      applyAudioPlaybackRate(element.current, playbackRateRef.current);
      if (source.wantsPlay) playSource(source);
    } catch (error) {
      if (active.current === source && !source.controller.signal.aborted) {
        setError(error instanceof Error ? error.message : "音频读取失败，请重试");
      }
    } finally {
      source.fetching = false;
      if (active.current === source) setLoading(false);
    }
  }

  function select(next: PodcastEpisode, startPosition: number, autoplay: boolean, preload = false) {
    if (active.current?.episode.id === next.id) {
      if (autoplay) play();
      return;
    }
    checkpoint(true);
    dispose();
    const safeDur = safeLength(next.duration_seconds);
    const safeStart = Number.isFinite(startPosition) && startPosition > 0 ? startPosition : 0;
    const resumeAt = safeDur > 0 && safeStart >= safeDur ? 0 : safeStart;
    const source: Source = {
      episode: next,
      controller: new AbortController(),
      position: resumeAt,
      wantsPlay: autoplay,
      lastSaved: resumeAt,
      started: false,
      fetching: false,
    };
    active.current = source;
    durationRef.current = safeDur;
    setEpisode(next);
    setPosition(resumeAt);
    setDuration(safeDur);
    setPlaying(false);
    setLoading(false);
    setError("");
    if (autoplay || preload) void fetchSource(source);
  }

  function play() {
    const source = active.current;
    if (!source) return;
    source.wantsPlay = true;
    if (source.url) {
      if (element.current?.ended) {
        element.current.currentTime = 0;
        source.position = 0;
      }
      playSource(source);
    } else {
      void fetchSource(source);
    }
  }

  function wantsPlayback() {
    return !!active.current?.wantsPlay;
  }

  function getSelection(): Readonly<Pick<Source, "episode">> | null {
    return active.current;
  }

  function pause() {
    if (active.current) active.current.wantsPlay = false;
    element.current?.pause();
  }

  function seek(time: number) {
    if (!active.current || !Number.isFinite(time)) return;
    const maxDur = durationRef.current;
    const next = Math.min(Math.max(0, time), maxDur);
    active.current.position = next;
    if (element.current && active.current.url) element.current.currentTime = next;
    active.current.lastSaved = next;
    setPosition(next);
    callbacks.current.progress(active.current.episode.id, next, true);
  }

  useEffect(() => {
    const audio = element.current;
    if (!audio) return;
    const metadata = () => {
      const source = active.current;
      if (!source?.url) return;
      const length =
        Number.isFinite(audio.duration) && audio.duration > 0
          ? audio.duration
          : safeLength(source.episode.duration_seconds);
      durationRef.current = length;
      setDuration(length);
      audio.currentTime = length > 0 ? Math.min(Math.max(0, source.position), length) : 0;
      applyAudioPlaybackRate(audio, playbackRateRef.current);
    };
    const onPlay = () => {
      if (!active.current?.url) return;
      applyAudioPlaybackRate(audio, playbackRateRef.current);
      active.current.started = true;
      setPlaying(true);
    };
    const onPause = () => {
      setPlaying(false);
      if (active.current?.started && audio.paused) active.current.wantsPlay = false;
      checkpoint(true);
    };
    const onTime = () => {
      if (!active.current?.url || audio.readyState === 0) return;
      if (Number.isFinite(audio.currentTime)) {
        setPosition(Math.max(0, audio.currentTime));
      }
      checkpoint(false);
    };
    const onEnd = () => {
      if (!active.current?.url) return;
      setPlaying(false);
      callbacks.current.progress(active.current.episode.id, 0, true);
      callbacks.current.ended();
    };
    const onError = () => {
      const source = active.current;
      if (!source?.url) return;
      URL.revokeObjectURL(source.url);
      source.url = undefined;
      source.wantsPlay = false;
      setPlaying(false);
      setError("音频无法播放，请重试");
    };
    const onPageHide = () => checkpoint(true);
    const visibility = () => {
      if (document.visibilityState === "hidden") checkpoint(true);
    };
    audio.addEventListener("loadedmetadata", metadata);
    audio.addEventListener("playing", onPlay);
    audio.addEventListener("pause", onPause);
    audio.addEventListener("timeupdate", onTime);
    audio.addEventListener("ended", onEnd);
    audio.addEventListener("error", onError);
    window.addEventListener("pagehide", onPageHide);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      audio.removeEventListener("loadedmetadata", metadata);
      audio.removeEventListener("playing", onPlay);
      audio.removeEventListener("pause", onPause);
      audio.removeEventListener("timeupdate", onTime);
      audio.removeEventListener("ended", onEnd);
      audio.removeEventListener("error", onError);
      window.removeEventListener("pagehide", onPageHide);
      document.removeEventListener("visibilitychange", visibility);
      dispose();
    };
  }, [checkpoint, dispose]);

  return {
    element,
    episode,
    position,
    duration,
    playing,
    playbackRate,
    setPlaybackRate,
    error,
    loading,
    select,
    play,
    pause,
    seek,
    reset,
    wantsPlayback,
    getSelection,
  };
}

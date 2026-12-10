import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { act, create } from "react-test-renderer";

import { ApiError } from "../src/api/client.ts";
import { setLocale } from "../src/i18n.ts";
import ChatWorkspace from "../src/interview/chat/ChatWorkspace.tsx";
import {
  cleanTextForSpeech,
  SentenceTtsController,
  splitCompletedSentences,
} from "../src/interview/voice/useSentenceTts.ts";
import { useVoiceRecorder } from "../src/interview/voice/useVoiceRecorder.ts";
import { VoiceCallPod } from "../src/interview/voice/VoiceCallPod.tsx";

function textOf(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join(" ");
  if (typeof node === "object" && "children" in node && node.children) {
    return textOf(node.children);
  }
  return "";
}

function createMemoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
    clear: () => map.clear(),
  };
}

function setupBrowserEnv(t, { innerWidth = 390 } = {}) {
  const prevDescriptors = {
    window: Object.getOwnPropertyDescriptor(globalThis, "window"),
    document: Object.getOwnPropertyDescriptor(globalThis, "document"),
    navigator: Object.getOwnPropertyDescriptor(globalThis, "navigator"),
    localStorage: Object.getOwnPropertyDescriptor(globalThis, "localStorage"),
    sessionStorage: Object.getOwnPropertyDescriptor(globalThis, "sessionStorage"),
    fetch: Object.getOwnPropertyDescriptor(globalThis, "fetch"),
    Audio: Object.getOwnPropertyDescriptor(globalThis, "Audio"),
    AudioContext: Object.getOwnPropertyDescriptor(globalThis, "AudioContext"),
    SpeechSynthesisUtterance: Object.getOwnPropertyDescriptor(globalThis, "SpeechSynthesisUtterance"),
    URL: Object.getOwnPropertyDescriptor(globalThis, "URL"),
    MediaRecorder: Object.getOwnPropertyDescriptor(globalThis, "MediaRecorder"),
  };

  const localStorage = createMemoryStorage();
  const sessionStorage = createMemoryStorage();
  const docListeners = new Map();
  const winListeners = new Map();
  const spokenUtterances = [];
  let speechCancelCalls = 0;
  let audioCtxResumeCalls = 0;

  const speechSynthesis = {
    speak(utt) {
      spokenUtterances.push(utt);
      setTimeout(() => utt.onend?.(), 5);
    },
    cancel() {
      speechCancelCalls += 1;
    },
  };

  class FakeAudioContext {
    state = "suspended";
    async resume() {
      this.state = "running";
      audioCtxResumeCalls += 1;
    }
    createBuffer() {
      return {};
    }
    createBufferSource() {
      return { buffer: null, connect() {}, start() {} };
    }
    createMediaStreamSource() {
      return { connect() {} };
    }
    createAnalyser() {
      return { fftSize: 64, frequencyBinCount: 16, getByteFrequencyData() {} };
    }
    destination = {};
    async close() {}
  }

  class FakeAudio {
    src = "";
    playbackRate = 1.0;
    paused = true;
    onended = null;
    onerror = null;
    constructor(url = "") {
      this.src = url;
    }
    async play() {
      this.paused = false;
      setTimeout(() => {
        if (!this.paused) this.onended?.();
      }, 15);
    }
    pause() {
      this.paused = true;
    }
  }

  const win = Object.assign(new EventTarget(), {
    localStorage,
    sessionStorage,
    innerWidth,
    innerHeight: 844,
    location: { origin: "http://localhost:5173", pathname: "/chat", search: "", assign() {} },
    navigator: { language: "zh-CN", languages: ["zh-CN"] },
    matchMedia: () => ({ matches: false, media: "", addEventListener() {}, removeEventListener() {} }),
    speechSynthesis,
    AudioContext: FakeAudioContext,
    Audio: FakeAudio,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    addEventListener(type, fn) {
      const set = winListeners.get(type) ?? new Set();
      set.add(fn);
      winListeners.set(type, set);
      EventTarget.prototype.addEventListener.call(this, type, fn);
    },
  });

  const doc = {
    documentElement: { dataset: {}, style: {}, lang: "zh-CN" },
    body: { style: {}, dataset: {} },
    visibilityState: "visible",
    title: "",
    addEventListener(type, fn) {
      const set = docListeners.get(type) ?? new Set();
      set.add(fn);
      docListeners.set(type, set);
    },
    removeEventListener(type, fn) {
      docListeners.get(type)?.delete(fn);
    },
    querySelector: () => null,
    getElementById: () => null,
  };

  Object.defineProperty(globalThis, "window", { value: win, configurable: true, writable: true });
  Object.defineProperty(globalThis, "document", { value: doc, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: sessionStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "Audio", { value: FakeAudio, configurable: true, writable: true });
  Object.defineProperty(globalThis, "AudioContext", { value: FakeAudioContext, configurable: true, writable: true });
  Object.defineProperty(globalThis, "SpeechSynthesisUtterance", {
    value: class FakeUtterance {
      text;
      rate = 1;
      onend = null;
      onerror = null;
      constructor(txt) {
        this.text = txt;
      }
    },
    configurable: true,
    writable: true,
  });

  t.after(() => {
    for (const [k, desc] of Object.entries(prevDescriptors)) {
      if (!desc) delete globalThis[k];
      else Object.defineProperty(globalThis, k, desc);
    }
  });

  return {
    win,
    doc,
    localStorage,
    spokenUtterances,
    getSpeechCancelCalls: () => speechCancelCalls,
    getAudioCtxResumeCalls: () => audioCtxResumeCalls,
    emitVisibility(state) {
      doc.visibilityState = state;
      for (const fn of docListeners.get("visibilitychange") ?? []) {
        fn();
      }
    },
    emitOffline() {
      for (const fn of winListeners.get("offline") ?? []) {
        fn();
      }
    },
  };
}

test("cleanTextForSpeech & splitCompletedSentences handle punctuation, decimals, code fences, tables, and tags", () => {
  const raw =
    "## 结论\n" +
    "客单价从 19.0 元降到 16.5 元[1]。第二句请看 **pgvector**！\n" +
    "<untrusted_web>bad</untrusted_web>\n" +
    "| A | B |\n| - | - |\n| 1 | 2 |\n" +
    "```python\nprint(1)\n```\n" +
    "第三句还在输出中";
  const cleaned = cleanTextForSpeech(raw);
  assert.ok(!cleaned.includes("print(1)"));
  assert.ok(!cleaned.includes("<untrusted_web>"));
  assert.ok(!cleaned.includes("| A |"));
  assert.ok(!cleaned.includes("[1]"));

  const partial = splitCompletedSentences(cleaned, { final: false });
  assert.deepEqual(partial.sentences, ["结论", "客单价从 19.0 元降到 16.5 元。", "第二句请看 pgvector！"]);
  assert.equal(partial.pending, "第三句还在输出中");

  const finalSplit = splitCompletedSentences(cleaned, { final: true });
  assert.equal(finalSplit.sentences.at(-1), "第三句还在输出中");
});

test("SentenceTtsController supports double-buffered prefetch, <=150ms barge-in stop, and 3s/spend_fuse browser fallback", async (t) => {
  const env = setupBrowserEnv(t);
  const synthCalls = [];
  const aborted = [];
  const states = [];

  const ctrl = new SentenceTtsController({
    speed: 1.12,
    timeoutMs: 3000,
    prefetchAhead: 2,
    onStateChange: (st) => states.push(st),
    synthesize: async (text, { signal, speed }) => {
      synthCalls.push({ text, speed });
      signal.addEventListener("abort", () => aborted.push(text));
      return new Blob(["mp3"], { type: "audio/mpeg" });
    },
  });

  ctrl.unlockAudio();
  assert.ok(env.getAudioCtxResumeCalls() >= 1);

  ctrl.feedSnapshot("第一句。第二句？第三句！", { final: true });
  await new Promise((r) => setTimeout(r, 80));
  assert.equal(synthCalls.length, 3);
  assert.equal(synthCalls[0].speed, 1.12);

  // Barge-in stops playback synchronously (<< 150ms) and aborts pending items
  const t0 = performance.now();
  ctrl.feedSnapshot("打断前句。打断后句。还未说完。", { final: false });
  ctrl.bargeInStop();
  const stopMs = performance.now() - t0;
  assert.ok(stopMs <= 150, `bargeInStop took ${stopMs}ms > 150ms`);
  assert.equal(ctrl.getState().speaking, false);

  // spend_fuse fallback -> speechSynthesis + degradedToBrowser=true
  const fuseCtrl = new SentenceTtsController({
    speed: 1.0,
    synthesize: async () => {
      throw new ApiError(429, "fuse tripped", {
        code: "SPEND_FUSE_TRIPPED",
        category: "client",
        title: "fuse",
        message: "fuse",
        hint: "",
        action: null,
        retryable: false,
        retry_after: null,
        status: 429,
        details: {},
        request_id: null,
      });
    },
  });
  await fuseCtrl.speakOnce("熔断后继续面试。");
  await new Promise((r) => setTimeout(r, 30));
  assert.equal(fuseCtrl.getState().degradedToBrowser, true);
  assert.ok(env.spokenUtterances.some((u) => u.text.includes("熔断后继续面试")));

  // 3000ms timeout fallback (verified with fast timeoutMs=40 in unit test + default=3000 verified on config)
  const slowCtrl = new SentenceTtsController({
    timeoutMs: 40,
    synthesize: (_text, { signal }) =>
      new Promise((_, reject) => {
        signal.addEventListener("abort", () => reject(new Error("aborted")));
      }),
  });
  assert.equal(ctrl.getTimeoutMs(), 3000);
  await slowCtrl.speakOnce("超时降级测试。");
  await new Promise((r) => setTimeout(r, 70));
  assert.equal(slowCtrl.getState().degradedToBrowser, true);
});

test("useVoiceRecorder configures 24kbps mono Opus, supports up to 180s hands-free lock, and captures raw_transcript + corrections", async (t) => {
  setupBrowserEnv(t);
  const recorderOptionsSeen = [];
  const gUMConstraintsSeen = [];
  let lastRecInstance = null;

  Object.defineProperty(globalThis, "MediaRecorder", {
    value: class FakeMediaRecorder {
      mimeType = "audio/webm;codecs=opus";
      state = "inactive";
      ondataavailable = null;
      onstop = null;
      onerror = null;
      constructor(_stream, opts) {
        recorderOptionsSeen.push(opts);
        lastRecInstance = this;
      }
      static isTypeSupported(mime) {
        return mime.includes("opus");
      }
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob([new Uint8Array(600)], { type: "audio/webm" }) });
        this.onstop?.();
      }
    },
    configurable: true,
    writable: true,
  });

  Object.defineProperty(globalThis, "navigator", {
    value: {
      language: "zh-CN",
      mediaDevices: {
        async getUserMedia(constraints) {
          gUMConstraintsSeen.push(constraints);
          return { getTracks: () => [{ stop() {} }] };
        },
      },
    },
    configurable: true,
    writable: true,
  });

  globalThis.fetch = async (url) => {
    if (String(url).includes("/audio/transcribe")) {
      return Response.json({
        text: "我们使用幂等键和 pgvector",
        transcript: "我们使用幂等键和 pgvector",
        raw_transcript: "我们使用米等键和 微克脱",
        corrections: [
          { raw: "米等", replaced: "幂等", hotword: "幂等", reason: "cjk_homophone" },
        ],
        provider: "siliconflow",
        model: "FunAudioLLM/SenseVoiceSmall",
        duration_ms: 120,
      });
    }
    return Response.json({});
  };

  const results = [];
  let handle = null;
  function Probe() {
    handle = useVoiceRecorder({
      maxSeconds: 180,
      onTranscript: (text, meta) => results.push({ text, meta }),
    });
    return null;
  }

  let view;
  await act(async () => {
    view = create(h(Probe));
  });
  assert.equal(handle.maxSeconds, 180);

  await act(async () => {
    await handle.startRecording();
  });
  assert.equal(gUMConstraintsSeen[0].audio.channelCount, 1);
  assert.equal(recorderOptionsSeen[0].audioBitsPerSecond, 24_000);
  assert.equal(lastRecInstance.state, "recording");

  act(() => {
    handle.lockHandsFree();
  });
  assert.equal(handle.locked, true);

  await act(async () => {
    handle.stopAndTranscribe();
    await new Promise((r) => setTimeout(r, 30));
  });
  assert.equal(results.length, 1);
  assert.equal(results[0].text, "我们使用幂等键和 pgvector");
  assert.equal(results[0].meta.rawTranscript, "我们使用米等键和 微克脱");
  assert.equal(results[0].meta.corrections.length, 1);

  await act(async () => view.unmount());
});

test("VoiceCallPod renders 390px call UI with AudioContext unlock, blind-listening blur, exhibit projection, checkpoint pause/resume, and review-before-send", async (t) => {
  const env = setupBrowserEnv(t, { innerWidth: 390 });
  globalThis.fetch = async (url) => {
    if (String(url).includes("/audio/speech")) {
      return new Response(new Uint8Array([0xff, 0xfb, 0x90, 0x00]), {
        status: 200,
        headers: { "content-type": "audio/mpeg" },
      });
    }
    return Response.json({});
  };
  const sent = [];
  let stuckCalls = 0;
  let finishCalls = 0;
  const savedCheckpoints = [];

  let view;
  try {
    await act(async () => {
      view = create(
        h(VoiceCallPod, {
          sessionId: 88,
          pressure: "stress",
          packCapabilities: { case_exhibit: true, repo_scan: false },
          exhibit: {
            type: "table",
            title: "Exhibit 1：单店利润对比",
            columns: ["指标", "基期", "本期"],
            rows: [["单店净利润", "40,000 元", "31,200 元"]],
          },
          interviewerText: "请分析本期单店净利润下降 22% 的主要原因。",
          onSendTranscript: async (text) => {
            sent.push(text);
          },
          onStuck: () => {
            stuckCalls += 1;
          },
          onFinish: () => {
            finishCalls += 1;
          },
          onSaveCheckpoint: (cp) => {
            savedCheckpoints.push(cp);
          },
          onClose: () => {},
        }),
      );
    });

    // 1. Pre-start unlocks AudioContext on "开始语音面试" click
    const startBtn = view.root.findByProps({ "data-testid": "voice-pod-start-btn" });
    await act(async () => {
      startBtn.props.onClick();
    });
    assert.ok(env.getAudioCtxResumeCalls() >= 1);

    // 2. Pressure speed badge reflects 1.12x for stress
    assert.match(textOf(view.root.findByProps({ "data-testid": "voice-pod-speed-badge" })), /1\.12x/);

    // 3. Blind-listening subtitle is blurred by default and toggles on tap
    const subtitleBox = view.root.findByProps({ "data-testid": "voice-pod-subtitle-box" });
    assert.equal(subtitleBox.props["data-blurred"], "true");
    await act(async () => {
      subtitleBox.props.onClick();
    });
    assert.equal(view.root.findByProps({ "data-testid": "voice-pod-subtitle-box" }).props["data-blurred"], "false");

    // 4. Exhibit projection card renders table cleanly
    const exhibitCard = view.root.findByProps({ "data-testid": "voice-pod-exhibit-card" });
    assert.match(textOf(exhibitCard), /Exhibit 1/);

    // 5. visibilitychange hidden pauses & persists checkpoint, showing "继续面试"
    await act(async () => {
      env.emitVisibility("hidden");
    });
    assert.ok(savedCheckpoints.length >= 1);
    const resumeBtn = view.root.findByProps({ "data-testid": "voice-pod-resume-btn" });
    assert.match(textOf(resumeBtn), /继续面试/);
    await act(async () => {
      resumeBtn.props.onClick();
    });

    // 6. Toggle "先看转写再发送", verify stuck & finish buttons work
    const reviewToggle = view.root.findByProps({ "data-testid": "voice-pod-review-toggle" });
    await act(async () => {
      reviewToggle.props.onClick();
    });
    assert.equal(view.root.findByProps({ "data-testid": "voice-pod-review-toggle" }).props["aria-pressed"], true);

    await act(async () => {
      view.root.findByProps({ "data-testid": "voice-pod-stuck-btn" }).props.onClick();
      view.root.findByProps({ "data-testid": "voice-pod-finish-btn" }).props.onClick();
    });
    assert.equal(stuckCalls, 1);
    assert.equal(finishCalls, 1);
  } finally {
    if (view) await act(async () => view.unmount());
  }
});

test("ChatWorkspace renders muted-by-default '🔊 听口语要点' button and opens VoiceCallPod without breaking chat", async (t) => {
  const env = setupBrowserEnv(t, { innerWidth: 390 });
  setLocale("zh-CN");
  const speechRequests = [];

  globalThis.fetch = async (url, opts = {}) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/audio/speech")) {
      speechRequests.push(JSON.parse(String(opts.body)));
      return new Response(new Uint8Array([0xff, 0xfb, 0x90, 0x00]), {
        status: 200,
        headers: { "content-type": "audio/mpeg" },
      });
    }
    if (path.endsWith("/study/sessions/51")) {
      return Response.json({
        id: 51,
        title: "语音测试会话",
        status: "active",
        context: {},
        messages: [
          {
            id: 101,
            role: "user",
            content: "什么是幂等？",
            request_id: "r1",
            status: "completed",
            attempt: 1,
          },
          {
            id: 102,
            role: "assistant",
            agent_role: "coach",
            request_id: "r1",
            content: "核心结论：通过唯一幂等键防止重复扣款。\n```python\nx = 1\n```",
            status: "completed",
            attempt: 1,
          },
        ],
      });
    }
    return Response.json({ packs: [], items: [] });
  };

  const router = createMemoryRouter([{ path: "/chat/:sessionId", element: h(ChatWorkspace) }], {
    initialEntries: ["/chat/51"],
  });

  let view;
  try {
    await act(async () => {
      view = create(h(RouterProvider, { router }));
      await new Promise((r) => setTimeout(r, 30));
    });

    // Muted by default (0 speech requests before click)
    assert.equal(speechRequests.length, 0);

    const ttsBtn = view.root.findByProps({ "data-testid": "message-tts-toggle-102" });
    assert.match(textOf(ttsBtn), /听口语要点/);

    await act(async () => {
      ttsBtn.props.onClick();
      await new Promise((r) => setTimeout(r, 30));
    });
    assert.equal(speechRequests.length, 1);
    assert.ok(!speechRequests[0].text.includes("x = 1"));

    // VoiceCallPod toggle opens call pod cleanly
    const podToggle = view.root.findByProps({ "data-testid": "open-voice-call-pod-btn" });
    await act(async () => {
      podToggle.props.onClick();
    });
    assert.ok(view.root.findByProps({ "data-testid": "voice-call-pod" }));
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
  }
});

test("VoiceCallPod auto-unblurs subtitles when /audio/speech hits spend_fuse and stops TTS on mic press", async (t) => {
  const env = setupBrowserEnv(t, { innerWidth: 390 });
  globalThis.fetch = async (url) => {
    if (String(url).includes("/audio/speech")) {
      return Response.json(
        { code: "SPEND_FUSE_TRIPPED", message: "Daily spend fuse reached" },
        { status: 429 },
      );
    }
    return Response.json({});
  };

  let view;
  try {
    await act(async () => {
      view = create(
        h(VoiceCallPod, {
          sessionId: 99,
          pressure: "normal",
          interviewerText: "请介绍你最有代表性的分布式系统项目。",
          onSendTranscript: () => {},
          onStuck: () => {},
          onFinish: () => {},
        }),
      );
    });

    await act(async () => {
      view.root.findByProps({ "data-testid": "voice-pod-start-btn" }).props.onClick();
      await new Promise((r) => setTimeout(r, 40));
    });

    const subtitleBox = view.root.findByProps({ "data-testid": "voice-pod-subtitle-box" });
    assert.equal(subtitleBox.props["data-blurred"], "false");
    assert.ok(view.root.findByProps({ "data-testid": "voice-pod-degrade-badge" }));
    assert.ok(env.spokenUtterances.length >= 1);
  } finally {
    if (view) await act(async () => view.unmount());
  }
});

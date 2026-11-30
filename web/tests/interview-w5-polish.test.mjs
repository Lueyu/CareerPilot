import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createElement as h } from "react";
import { MemoryRouter } from "react-router-dom";
import { act, create } from "react-test-renderer";
import { EvidenceGauge } from "../src/interview/kit/EvidenceGauge.tsx";
import { HonestRadar } from "../src/interview/kit/HonestRadar.tsx";
import { LiveWaveform } from "../src/interview/kit/MotionFeedback.tsx";
import { RotaryKnob } from "../src/interview/kit/RotaryKnob.tsx";

function renderEl(el) {
  let view;
  act(() => {
    view = create(el);
  });
  return view;
}

function textOf(node) {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (!node || typeof node !== "object") return "";
  if (Array.isArray(node.children)) return node.children.map(textOf).join(" ");
  return "";
}

test("W5 HonestRadar + EvidenceGauge interactive selection keeps UNKNOWN distinct from zero", () => {
  const domains = [
    { key: "orch", name: "工具编排与幂等", current: 2.5, target: 4.0, status: "GAP" },
    { key: "rag", name: "RAG 检索架构", current: 4.0, target: 4.0, status: "PASS" },
    { key: "eval", name: "多智能体评测", current: 3.1, target: 4.0, status: "PARTIAL" },
    { key: "sec", name: "线上安全护栏", current: null, target: 4.0, status: "UNKNOWN" },
  ];
  let selected = "";
  const view = renderEl(
    h(
      MemoryRouter,
      null,
      h(
        "div",
        null,
        h(HonestRadar, {
          domains,
          selectedKey: "orch",
          onSelectDomain: (d) => {
            selected = d.key;
          },
        }),
        h(EvidenceGauge, {
          domains,
          selectedKey: "orch",
          onSelectDomain: (d) => {
            selected = d.key;
          },
          subtitle: "有独立证据",
          unknownLabel: "域 UNKNOWN",
        }),
      ),
    ),
  );
  try {
    const txt = textOf(view.root);
    assert.match(txt, /3\s*\/\s*4/);
    assert.ok(txt.includes("1"));
    assert.ok(txt.includes("域 UNKNOWN"));
    const unknownButtons = view.root.findAll(
      (n) =>
        n.props?.role === "button" &&
        typeof n.props?.["aria-label"] === "string" &&
        n.props["aria-label"].includes("线上安全护栏"),
    );
    assert.ok(unknownButtons.length >= 1);
    act(() => {
      unknownButtons[0].props.onClick();
    });
    assert.equal(selected, "sec");
  } finally {
    act(() => view.unmount());
  }
});

test("W5 Podcast 26-tick speed RotaryKnob steps smoothly by 0.05x without major-stop overshoot and LiveWaveform seeks accurately", () => {
  const SPEED_MIN = 0.75;
  const SPEED_STEP = 0.05;
  const SPEED_TICKS = 26;
  const stops = [
    { value: 1.0, label: "1.00×" },
    { value: 1.25, label: "1.25×" },
    { value: 1.5, label: "1.50×" },
  ];
  let speed = 1.0;
  let seekedRatio = -1;

  function makeTree() {
    const fineStep = Math.round((speed - SPEED_MIN) / SPEED_STEP);
    return h(
      "div",
      null,
      h(RotaryKnob, {
        title: "精密倍速拨盘",
        value: 1.0,
        detents: stops,
        precisionSteps: SPEED_TICKS,
        fineStep,
        formatValue: (_d, fs) => `${(SPEED_MIN + fs * SPEED_STEP).toFixed(2)}×`,
        onFineStepChange: (fs) => {
          speed = Number((SPEED_MIN + fs * SPEED_STEP).toFixed(2));
        },
        onChange: () => {},
      }),
      h(LiveWaveform, {
        playing: true,
        bars: 24,
        progress: 0.25,
        onSeek: (r) => {
          seekedRatio = r;
        },
      }),
    );
  }

  const view = renderEl(makeTree());
  try {
    const sliders = view.root.findAllByProps({ role: "slider" });
    const knobSlider = sliders[0];
    const waveSlider = sliders[1];
    assert.equal(knobSlider.props["aria-valuetext"], "1.00×");
    act(() => {
      knobSlider.props.onKeyDown({ key: "ArrowRight", preventDefault() {} });
    });
    assert.equal(speed, 1.05);
    act(() => {
      view.update(makeTree());
    });
    assert.equal(view.root.findAllByProps({ role: "slider" })[0].props["aria-valuetext"], "1.05×");

    act(() => {
      waveSlider.props.onKeyDown({ key: "ArrowRight", preventDefault() {} });
    });
    assert.ok(seekedRatio > 0.25);
  } finally {
    act(() => view.unmount());
  }
});

test("W5 cleanup audit: zero window.confirm/window.prompt and no static inline style in InterviewNotes", () => {
  const notesSrc = readFileSync(
    new URL("../src/interview/library/InterviewNotes.tsx", import.meta.url),
    "utf8",
  );
  assert.ok(!notesSrc.includes("window.confirm"));
  assert.ok(!notesSrc.includes("window.prompt"));
  assert.ok(!notesSrc.includes("style={{"));
  assert.ok(notesSrc.includes("cp-split-review"));
  assert.ok(notesSrc.includes("AI 草稿"));
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { MemoryRouter } from "react-router-dom";
import { act, create } from "react-test-renderer";
import { answerPayload } from "../src/lib/coreLoop.ts";
import { answered, canonicalFormat, parseBlankSegments } from "../src/interview/exam/examState.ts";
import { ExamConfiguration } from "../src/interview/exam/ExamConfiguration.tsx";
import { TimedExam } from "../src/interview/exam/TimedExam.tsx";

function renderElement(el, options) {
  let view;
  act(() => {
    view = create(el, options);
  });
  return view;
}

test("examState handles all 6 question formats, structured answers, and inline blank parsing", () => {
  assert.equal(canonicalFormat("mcq"), "single_choice");
  assert.equal(canonicalFormat("single_choice"), "single_choice");
  assert.equal(canonicalFormat("multi_choice"), "multi_choice");
  assert.equal(canonicalFormat("fill_blank"), "fill_blank");
  assert.equal(canonicalFormat("spot_bug"), "spot_bug");
  assert.equal(canonicalFormat("code"), "code");
  assert.equal(canonicalFormat("open"), "open");

  assert.equal(answered(0), true);
  assert.equal(answered(-1), false);
  assert.equal(answered({ choice_indices: [] }), false);
  assert.equal(answered({ choice_indices: [0, 2] }), true);
  assert.equal(answered({ blanks: ["", "  "] }), false);
  assert.equal(answered({ blanks: ["UNCERTAIN", ""] }), true);
  assert.equal(answered({ choice_index: null, reason: "" }), false);
  assert.equal(answered({ choice_index: 1, reason: "" }), true);

  const segs = parseBlankSegments("Mark as {{blank_0}} and guard via {{blank_1}}.", 2);
  assert.deepEqual(segs, [
    { kind: "text", text: "Mark as " },
    { kind: "blank", index: 0 },
    { kind: "text", text: " and guard via " },
    { kind: "blank", index: 1 },
    { kind: "text", text: "." },
  ]);

  assert.deepEqual(
    answerPayload(
      {
        order_no: 2,
        short_code: "Q2",
        title: "MC",
        qtype: "multi_choice",
        options: ["A", "B", "C"],
        skill: null,
      },
      { choice_indices: [2, 0, 2] },
    ),
    { order_no: 2, structured_answer: { choice_indices: [0, 2] } },
  );
  assert.deepEqual(
    answerPayload(
      {
        order_no: 3,
        short_code: "Q3",
        title: "FB",
        qtype: "fill_blank",
        options: null,
        skill: null,
      },
      { blanks: ["UNCERTAIN", "CAS"] },
    ),
    { order_no: 3, structured_answer: { blanks: ["UNCERTAIN", "CAS"] } },
  );
  assert.deepEqual(
    answerPayload(
      {
        order_no: 4,
        short_code: "Q4",
        title: "SB",
        qtype: "spot_bug",
        options: ["A", "B"],
        skill: null,
      },
      { choice_index: 1, reason: "race" },
    ),
    {
      order_no: 4,
      choice_index: 1,
      text_answer: "race",
      structured_answer: { choice_index: 1, reason: "race" },
    },
  );
});

test("ExamConfiguration renders all 7 format cards with PrecisionSteppers, AI Live source, and duration RotaryKnob", () => {
  const view = renderElement(h(MemoryRouter, null, h(ExamConfiguration, { topic: "Agent 幂等" })));
  try {
    const cards = view.root.findAll((n) => typeof n.props?.["data-format"] === "string");
    assert.deepEqual(
      cards.map((c) => c.props["data-format"]),
      ["single_choice", "multi_choice", "fill_blank", "spot_bug", "open", "case_proposal", "code"],
    );
    const steppers = view.root.findAllByProps({ role: "spinbutton" });
    assert.equal(steppers.length, 7);
    const knob = view.root.findByProps({ role: "slider" });
    assert.equal(knob.props["aria-valuetext"], "30 min");
    const mixFieldset = view.root.findByProps({ "aria-labelledby": "cp-exam-mix-heading" });
    assert.equal(mixFieldset.type, "fieldset");
    assert.equal(view.root.findAllByType("legend").length, 0);
  } finally {
    act(() => view.unmount());
  }
});

test("ExamConfiguration duration RotaryKnob steps monotonically across 5-90m, maps presets 1:1, and highlights only exact presets", () => {
  const listeners = new Map();
  const view = renderElement(h(MemoryRouter, null, h(ExamConfiguration, { topic: "Agent 幂等" })), {
    createNodeMock(element) {
      if (
        element.type === "div" &&
        typeof element.props?.className === "string" &&
        element.props.className.includes("cp-knob-dial")
      ) {
        return {
          addEventListener(type, fn) {
            listeners.set(type, fn);
          },
          removeEventListener(type) {
            listeners.delete(type);
          },
        };
      }
      return null;
    },
  });
  try {
    const dial = () => view.root.findByProps({ role: "slider" });
    const detentButtons = () =>
      view.root
        .findAllByType("button")
        .filter((b) => String(b.props.className ?? "").includes("cp-knob-detent-btn"));
    const detentByLabel = (label) => {
      const btn = detentButtons().find((b) => b.children.join("").trim() === label);
      assert.ok(btn, `Expected detent button ${label}`);
      return btn;
    };
    const activeLabels = () =>
      detentButtons()
        .filter((b) => b.props["aria-pressed"] === true)
        .map((b) => b.children.join("").trim());

    // Default 30 min with only 30m highlighted
    assert.equal(dial().props["aria-valuetext"], "30 min");
    assert.deepEqual(activeLabels(), ["30m"]);

    // Clicking each preset button once AND a second time stays locked to exact duration
    for (const [label, expected] of [
      ["30m", "30 min"],
      ["15m", "15 min"],
      ["45m", "45 min"],
      ["60m", "60 min"],
    ]) {
      act(() => detentByLabel(label).props.onClick());
      assert.equal(dial().props["aria-valuetext"], expected);
      assert.deepEqual(activeLabels(), [label]);
      act(() => detentByLabel(label).props.onClick());
      assert.equal(dial().props["aria-valuetext"], expected);
      assert.deepEqual(activeLabels(), [label]);
    }

    // Home -> 5 min, then ArrowRight traverses every 5m increment monotonically through 90 min
    act(() => dial().props.onKeyDown({ key: "Home", preventDefault() {} }));
    assert.equal(dial().props["aria-valuetext"], "5 min");
    assert.deepEqual(activeLabels(), []);

    const visitedUp = [dial().props["aria-valuetext"]];
    for (let i = 0; i < 17; i += 1) {
      act(() => dial().props.onKeyDown({ key: "ArrowRight", preventDefault() {} }));
      visitedUp.push(dial().props["aria-valuetext"]);
    }
    assert.deepEqual(
      visitedUp,
      Array.from({ length: 18 }, (_, idx) => `${5 + idx * 5} min`),
    );

    // ArrowLeft traverses every 5m increment monotonically back down to 5 min
    const visitedDown = [dial().props["aria-valuetext"]];
    for (let i = 0; i < 17; i += 1) {
      act(() => dial().props.onKeyDown({ key: "ArrowLeft", preventDefault() {} }));
      visitedDown.push(dial().props["aria-valuetext"]);
    }
    assert.deepEqual(
      visitedDown,
      Array.from({ length: 18 }, (_, idx) => `${90 - idx * 5} min`),
    );

    // Non-preset value 20 min must NOT falsely highlight 15m, and clicking 15m snaps to 15 min (not 5 min)
    act(() => detentByLabel("15m").props.onClick());
    act(() => dial().props.onKeyDown({ key: "ArrowRight", preventDefault() {} }));
    assert.equal(dial().props["aria-valuetext"], "20 min");
    assert.deepEqual(activeLabels(), []);
    act(() => detentByLabel("15m").props.onClick());
    assert.equal(dial().props["aria-valuetext"], "15 min");
    assert.deepEqual(activeLabels(), ["15m"]);

    // Wheel scrolling up from 30 min crosses 40 min -> 45 min -> 50 min without snapping back
    act(() => detentByLabel("30m").props.onClick());
    const wheel = listeners.get("wheel");
    assert.equal(typeof wheel, "function");
    for (const expected of ["35 min", "40 min", "45 min", "50 min"]) {
      act(() => wheel({ deltaY: -40, preventDefault() {} }));
      assert.equal(dial().props["aria-valuetext"], expected);
    }

    // PageUp / PageDown jump cleanly across anchors 5 <-> 15 <-> 30 <-> 45 <-> 60 <-> 90
    act(() => dial().props.onKeyDown({ key: "Home", preventDefault() {} }));
    for (const expected of ["15 min", "30 min", "45 min", "60 min", "90 min"]) {
      act(() => dial().props.onKeyDown({ key: "PageUp", preventDefault() {} }));
      assert.equal(dial().props["aria-valuetext"], expected);
    }
    for (const expected of ["60 min", "45 min", "30 min", "15 min", "5 min"]) {
      act(() => dial().props.onKeyDown({ key: "PageDown", preventDefault() {} }));
      assert.equal(dial().props["aria-valuetext"], expected);
    }

    // Vertical and horizontal pointer drags advance smoothly past 40 min -> 45 min+
    act(() => detentByLabel("30m").props.onClick());
    act(() =>
      dial().props.onPointerDown({
        pointerId: 10,
        button: 0,
        clientX: 100,
        clientY: 100,
        currentTarget: {},
      }),
    );
    act(() => dial().props.onPointerMove({ pointerId: 10, clientX: 100, clientY: 73 })); // +3 steps -> 45 min
    assert.equal(dial().props["aria-valuetext"], "45 min");
    act(() => dial().props.onPointerUp({ pointerId: 10, currentTarget: {} }));

    act(() =>
      dial().props.onPointerDown({
        pointerId: 11,
        button: 0,
        clientX: 100,
        clientY: 100,
        currentTarget: {},
      }),
    );
    act(() => dial().props.onPointerMove({ pointerId: 11, clientX: 127, clientY: 100 })); // +3 steps right -> 60 min
    assert.equal(dial().props["aria-valuetext"], "60 min");
    act(() => dial().props.onPointerUp({ pointerId: 11, currentTarget: {} }));
  } finally {
    act(() => view.unmount());
  }
});

test("TimedExam renders Smoked Obsidian cockpit with inline fill_blank slots and multi_choice checkboxes", () => {
  const attempt = {
    id: 42,
    kind: "bank_exam",
    status: "ACTIVE",
    source: "ai_live",
    mode: "test",
    duration_minutes: 30,
    started_at: new Date().toISOString(),
    deadline_at: new Date(Date.now() + 25 * 60_000).toISOString(),
    server_now: new Date().toISOString(),
    questions: [
      {
        order_no: 1,
        short_code: "LIVE-1",
        title: "Mark as {{blank_0}} and verify with {{blank_1}}.",
        qtype: "fill_blank",
        answer_format: "fill_blank",
        blanks_count: 2,
        ai_live: true,
        options: null,
        skill: "Agent 状态机",
        difficulty: 3,
      },
      {
        order_no: 2,
        short_code: "LIVE-2",
        title: "Select cache-safe practices",
        qtype: "multi_choice",
        answer_format: "multi_choice",
        ai_live: true,
        options: ["Pin prefix", "Add timestamp", "Mask old tool output"],
        skill: "KV Cache",
        difficulty: 3,
      },
    ],
  };
  const view = renderElement(
    h(
      MemoryRouter,
      null,
      h(TimedExam, {
        attempt,
        receivedAt: performance.now(),
        refresh: async () => attempt,
      }),
    ),
  );
  try {
    const blanks = view.root.findAllByProps({ type: "text" });
    assert.equal(blanks.length, 2);
    const navButtons = view.root.findAll(
      (n) => n.type === "button" && n.props?.className?.includes("cp-matrix-key"),
    );
    assert.equal(navButtons.length, 2);
    act(() => {
      navButtons[1].props.onClick();
    });
    const checkboxes = view.root.findAllByProps({ type: "checkbox" });
    assert.equal(checkboxes.length, 3);
  } finally {
    act(() => view.unmount());
  }
});

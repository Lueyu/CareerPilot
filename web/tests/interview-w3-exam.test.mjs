import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { MemoryRouter } from "react-router-dom";
import { act, create } from "react-test-renderer";
import { answerPayload } from "../src/lib/coreLoop.ts";
import { answered, canonicalFormat, parseBlankSegments } from "../src/interview/exam/examState.ts";
import { ExamConfiguration } from "../src/interview/exam/ExamConfiguration.tsx";

function renderElement(el) {
  let view;
  act(() => {
    view = create(el);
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

test("ExamConfiguration renders all 6 format cards with PrecisionSteppers, AI Live source, and duration RotaryKnob", () => {
  const view = renderElement(h(MemoryRouter, null, h(ExamConfiguration, { topic: "Agent 幂等" })));
  try {
    const cards = view.root.findAll((n) => typeof n.props?.["data-format"] === "string");
    assert.deepEqual(
      cards.map((c) => c.props["data-format"]),
      ["single_choice", "multi_choice", "fill_blank", "spot_bug", "open", "code"],
    );
    const steppers = view.root.findAllByProps({ role: "spinbutton" });
    assert.equal(steppers.length, 6);
    const knob = view.root.findByProps({ role: "slider" });
    assert.equal(knob.props["aria-valuetext"], "30 min");
  } finally {
    act(() => view.unmount());
  }
});

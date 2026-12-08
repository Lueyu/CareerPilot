import assert from "node:assert/strict";
import { test } from "node:test";
import {
  buildClientErrorDedupKey,
  createErrorTelemetrySync,
} from "../src/interview/tasks/errorTelemetrySync.ts";

test("client error telemetry sync deduplicates bursts, merges occurrences, and blocks self-loop", () => {
  let clock = 1_000_000;
  const sentBatches = [];
  const sync = createErrorTelemetrySync(
    (batch) => {
      sentBatches.push(batch);
    },
    {
      dedupTtlMs: 60_000,
      flushDelayMs: 60_000,
      maxBatchSize: 20,
      now: () => clock,
    },
  );

  // Self-loop guard: never enqueue errors originating from /tasks/errors/report
  assert.equal(
    sync.enqueue({
      code: "HTTP_500",
      path: "/api/v1/tasks/errors/report",
      message: "Reporter failed",
    }),
    false,
  );

  // 100 rapid identical errors across different numeric exam IDs fold into 1 queued item (capped at 50)
  for (let i = 0; i < 100; i += 1) {
    sync.enqueue({
      code: "INTERNAL_ERROR",
      status: 500,
      path: `/api/v1/exams/${1000 + i}/submit`,
      message: `Crash on item ${1000 + i}`,
    });
  }
  sync.flushNow();

  assert.equal(sentBatches.length, 1);
  assert.equal(sentBatches[0].length, 1);
  assert.equal(sentBatches[0][0].occurrences, 50);

  // Same error within dedup TTL (60s) is dropped silently
  clock += 10_000;
  assert.equal(
    sync.enqueue({
      code: "INTERNAL_ERROR",
      status: 500,
      path: "/api/v1/exams/9999/submit",
      message: "Crash on item 9999",
    }),
    false,
  );
  sync.flushNow();
  assert.equal(sentBatches.length, 1);

  // After TTL expires, same error can be synced again
  clock += 61_000;
  assert.equal(
    sync.enqueue({
      code: "INTERNAL_ERROR",
      status: 500,
      path: "/api/v1/exams/8888/submit",
      message: "Crash on item 8888",
    }),
    true,
  );
  sync.flushNow();
  assert.equal(sentBatches.length, 2);
  assert.equal(sentBatches[1][0].occurrences, 1);
});

test("buildClientErrorDedupKey prioritizes request_id and task_id before path/message", () => {
  const k1 = buildClientErrorDedupKey({
    code: "INTERNAL_ERROR",
    request_id: "req-123",
    path: "/api/v1/a",
  });
  const k2 = buildClientErrorDedupKey({
    code: "HTTP_500",
    request_id: "req-123",
    path: "/api/v1/b",
  });
  assert.equal(k1, "req:req-123");
  assert.equal(k1, k2);

  const t1 = buildClientErrorDedupKey({
    code: "EXAM_FAILED",
    task_id: "task_abc",
  });
  assert.equal(t1, "task:task_abc:EXAM_FAILED");
});

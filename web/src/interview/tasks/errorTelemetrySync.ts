import type { ClientErrorTelemetryItem } from '../../api/client';

export interface ErrorTelemetrySyncOptions {
  dedupTtlMs?: number;
  flushDelayMs?: number;
  maxBatchSize?: number;
  now?: () => number;
}

export interface ErrorTelemetrySync {
  enqueue: (item: ClientErrorTelemetryItem) => boolean;
  flushNow: () => void;
  reset: () => void;
}

const DEFAULT_DEDUP_TTL_MS = 5 * 60 * 1000;
const DEFAULT_FLUSH_DELAY_MS = 1500;
const DEFAULT_MAX_BATCH = 20;
const MAX_CACHE_ENTRIES = 200;

function normalizePath(path?: string | null): string {
  if (!path) return '';
  return path
    .split('?')[0]
    .split('#')[0]
    .replace(/\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b/g, ':uuid')
    .replace(/\/\d+(?=\/|$)/g, '/:id')
    .slice(0, 160);
}

export function buildClientErrorDedupKey(item: ClientErrorTelemetryItem): string {
  const reqId = (item.request_id || '').trim();
  if (reqId) return `req:${reqId}`;
  const taskId = (item.task_id || '').trim();
  if (taskId) return `task:${taskId}:${item.code}`;
  const path = normalizePath(item.path || item.page);
  const msg = (item.message || '')
    .replace(/\b\d+\b/g, '<n>')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase()
    .slice(0, 80);
  return `${item.code}|${item.status ?? ''}|${path}|${msg}`;
}

export function createErrorTelemetrySync(
  sendBatch: (items: ClientErrorTelemetryItem[]) => void | Promise<void>,
  options: ErrorTelemetrySyncOptions = {},
): ErrorTelemetrySync {
  const dedupTtlMs = options.dedupTtlMs ?? DEFAULT_DEDUP_TTL_MS;
  const flushDelayMs = options.flushDelayMs ?? DEFAULT_FLUSH_DELAY_MS;
  const maxBatchSize = Math.max(1, Math.min(options.maxBatchSize ?? DEFAULT_MAX_BATCH, 20));
  const now = options.now ?? (() => Date.now());

  const pending = new Map<string, ClientErrorTelemetryItem>();
  const recentlySent = new Map<string, number>();
  let timer: ReturnType<typeof setTimeout> | null = null;

  const pruneSentCache = (ts: number) => {
    for (const [k, sentAt] of recentlySent.entries()) {
      if (ts - sentAt >= dedupTtlMs) {
        recentlySent.delete(k);
      }
    }
    if (recentlySent.size > MAX_CACHE_ENTRIES) {
      const overflow = recentlySent.size - MAX_CACHE_ENTRIES;
      let removed = 0;
      for (const k of recentlySent.keys()) {
        recentlySent.delete(k);
        removed += 1;
        if (removed >= overflow) break;
      }
    }
  };

  const flushNow = () => {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
    if (pending.size === 0) return;
    const ts = now();
    const entries = Array.from(pending.entries()).slice(0, maxBatchSize);
    const batch: ClientErrorTelemetryItem[] = [];
    for (const [key, item] of entries) {
      pending.delete(key);
      recentlySent.set(key, ts);
      batch.push(item);
    }
    pruneSentCache(ts);
    try {
      const maybePromise = sendBatch(batch);
      if (maybePromise && typeof (maybePromise as Promise<void>).catch === 'function') {
        (maybePromise as Promise<void>).catch(() => undefined);
      }
    } catch {
      /* best-effort telemetry must never throw */
    }
    if (pending.size > 0 && timer === null) {
      timer = setTimeout(flushNow, flushDelayMs);
    }
  };

  const enqueue = (raw: ClientErrorTelemetryItem): boolean => {
    if (!raw || !raw.code) return false;
    // Never sync errors caused by the error reporter itself
    if (raw.path && raw.path.includes('/tasks/errors/report')) return false;
    const ts = now();
    pruneSentCache(ts);
    const key = buildClientErrorDedupKey(raw);
    const existing = pending.get(key);
    if (existing) {
      existing.occurrences = Math.min(50, (existing.occurrences ?? 1) + (raw.occurrences ?? 1));
      return false;
    }
    const lastSent = recentlySent.get(key);
    if (lastSent !== undefined && ts - lastSent < dedupTtlMs) {
      return false;
    }
    pending.set(key, {
      ...raw,
      code: String(raw.code).slice(0, 64),
      message: raw.message ? String(raw.message).slice(0, 500) : undefined,
      path: raw.path ? String(raw.path).slice(0, 200) : undefined,
      method: raw.method ? String(raw.method).slice(0, 16) : undefined,
      page: raw.page ? String(raw.page).slice(0, 200) : undefined,
      request_id: raw.request_id ? String(raw.request_id).slice(0, 128) : undefined,
      task_id: raw.task_id ? String(raw.task_id).slice(0, 64) : undefined,
      detail: raw.detail ? String(raw.detail).slice(0, 1200) : undefined,
      stack: raw.stack ? String(raw.stack).slice(0, 2000) : undefined,
      occurrences: Math.max(1, Math.min(raw.occurrences ?? 1, 50)),
    });
    if (pending.size >= maxBatchSize) {
      flushNow();
    } else if (timer === null) {
      timer = setTimeout(flushNow, flushDelayMs);
    }
    return true;
  };

  const reset = () => {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
    pending.clear();
    recentlySent.clear();
  };

  return { enqueue, flushNow, reset };
}

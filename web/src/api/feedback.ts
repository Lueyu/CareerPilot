import { t as translate } from '../i18n';
import { api } from './client';

export type FeedbackSubmission = { submission_id: string; message: string };
export type SendFeedback = (submission: FeedbackSubmission, signal: AbortSignal) => Promise<unknown>;

export type FeedbackSnapshotSourceKind =
  | 'chat_dislike'
  | 'chat_like'
  | 'global_feedback'
  | 'exam_ambiguity';

export interface FeedbackSnapshotInput {
  source_kind: FeedbackSnapshotSourceKind;
  session_id?: number | null;
  message_id?: number | null;
  trace_id?: string | null;
  route: string;
  viewport: string;
  reason_tag?: string | null;
  note?: string | null;
  context_summary?: Record<string, unknown>;
}

export interface FeedbackSnapshotResponse {
  id: number;
  status: string;
}

const LAST_TRACE_STORAGE_KEY = 'cp-last-active-trace-id';
let inMemoryLastTraceId: string | null = null;

export function setLastActiveTraceId(traceId: string | null | undefined): void {
  const normalized = typeof traceId === 'string' && traceId.trim() ? traceId.trim().slice(0, 128) : null;
  inMemoryLastTraceId = normalized;
  try {
    if (typeof window !== 'undefined') {
      (window as unknown as Record<string, unknown>).__cpLastTraceId = normalized;
    }
    if (normalized) {
      globalThis.sessionStorage?.setItem?.(LAST_TRACE_STORAGE_KEY, normalized);
    } else {
      globalThis.sessionStorage?.removeItem?.(LAST_TRACE_STORAGE_KEY);
    }
  } catch {
    /* ignore storage failures */
  }
}

export function getLastActiveTraceId(): string | null {
  if (inMemoryLastTraceId) return inMemoryLastTraceId;
  try {
    if (typeof window !== 'undefined') {
      const fromWindow = (window as unknown as Record<string, unknown>).__cpLastTraceId;
      if (typeof fromWindow === 'string' && fromWindow.trim()) return fromWindow.trim();
    }
    const stored = globalThis.sessionStorage?.getItem?.(LAST_TRACE_STORAGE_KEY);
    if (stored && stored.trim()) return stored.trim();
  } catch {
    /* ignore storage failures */
  }
  return null;
}

export function currentFeedbackRoute(): string {
  try {
    if (typeof window !== 'undefined' && window.location) {
      const raw = `${window.location.pathname || '/'}${window.location.search || ''}`;
      return raw.slice(0, 255) || '/';
    }
  } catch {
    /* non-browser env */
  }
  return '/';
}

export function currentFeedbackViewport(): string {
  try {
    if (typeof window !== 'undefined' && Number.isFinite(window.innerWidth) && Number.isFinite(window.innerHeight)) {
      return `${Math.max(1, Math.round(window.innerWidth))}x${Math.max(1, Math.round(window.innerHeight))}`;
    }
  } catch {
    /* non-browser env */
  }
  return '1440x900';
}

export function parseSessionIdFromRoute(route: string): number | null {
  const m = route.match(/^\/(?:study\/)?chat\/(\d+)(?:[/?#]|$)/);
  if (!m) return null;
  const parsed = Number(m[1]);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
}

export async function submitFeedbackSnapshot(
  input: FeedbackSnapshotInput,
): Promise<FeedbackSnapshotResponse> {
  const route = (input.route || currentFeedbackRoute()).slice(0, 255) || '/';
  const viewport = (input.viewport || currentFeedbackViewport()).slice(0, 32) || '1440x900';
  return api.post<FeedbackSnapshotResponse>('/feedback/snapshot', {
    source_kind: input.source_kind,
    session_id: input.session_id ?? null,
    message_id: input.message_id ?? null,
    trace_id: input.trace_id ?? null,
    route,
    viewport,
    reason_tag: input.reason_tag ?? null,
    note: input.note ? input.note.slice(0, 2000) : null,
    context_summary: input.context_summary ?? {},
  });
}

export function createFeedbackId(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  // Local installations can also run over HTTP on a LAN.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

export function feedbackResult(status: number, t = translate): string {
  switch (status) {
    case 401:
    case 403:
      return t('shell.feedbackUnauthorized');
    case 422:
      return t('shell.feedbackModerated');
    case 429:
      return t('shell.feedbackRateLimited');
    case 409:
      return t('shell.feedbackPending');
    case 503:
      return t('shell.feedbackUnavailable');
    default:
      return t('shell.feedbackUnconfirmed');
  }
}

export function feedbackWasSent(value: unknown): boolean {
  return typeof value === 'object' && value !== null && 'status' in value && value.status === 'sent';
}

export function feedbackDeliveryChannel(value: unknown): 'inbox' | 'email' {
  if (typeof value === 'object' && value !== null && 'delivery' in value && (value as { delivery?: unknown }).delivery === 'inbox') {
    return 'inbox';
  }
  return 'email';
}

const repository = 'https://github.com/Lueyu/InterviewBuddy';
export const feedbackForkUrl = repository + '/fork';

export function feedbackCompareUrl(owner: string, branch: string): string | undefined {
  if (!/^[a-z\d]+(?:-[a-z\d]+)*$/i.test(owner) || owner.length > 39) return;
  if (!branch || branch === '@' || branch.startsWith('-') || branch === 'HEAD' || branch.endsWith('.') ||
      /[~^:?*[\\]|\.\.|@\{/.test(branch) ||
      Array.from(branch).some(character => character <= ' ' || character === '\x7f') ||
      branch.split('/').some(part => !part || part.startsWith('.') || part.endsWith('.lock'))) return;
  try {
    const head = encodeURIComponent(branch);
    const ref = owner.toLowerCase() === 'lueyu' ? head : encodeURIComponent(owner) + ':' + head;
    return repository + '/compare/dev...' + ref + '?expand=1';
  } catch {
    return undefined;
  }
}

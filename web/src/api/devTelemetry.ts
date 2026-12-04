import { api, downloadNativeBlob } from './client';

export interface OpsSummaryData {
  generated_at: string;
  window_days: number;
  sample_count: number;
  business: {
    active_users: { dau: number; wau: number; mau: number };
    events: { total: number; last_24h: number };
    top_pages: { name: string; count: number }[];
    top_events: { name: string; count: number }[];
    regions: { name: string; users: number }[];
    devices: { name: string; users: number }[];
    languages: { name: string; users: number }[];
  };
  agent: {
    calls: number;
    ok_rate: number | null;
    errors: Record<string, number>;
    latency_ms: { p50: number | null; p95: number | null; p99: number | null; avg: number | null };
    ttft_ms: { p50: number | null; p95: number | null };
    tokens: { prompt: number; completion: number; total: number };
    cache?: {
      cached_tokens: number;
      cache_creation_tokens: number;
      hit_rate: number | null;
      savings_cny: number;
    };
    cache_hit_rate?: number | null;
    cache_savings_cny?: number;
    configured_cost_cny: number;
    unknown_cost_calls: number;
    cost_basis: string;
    cost_estimate_cny: number | null;
    finish_reasons: { name: string; count: number }[];
    stream_share: number | null;
    by_model: {
      model: string;
      calls: number;
      errors: number;
      avg_ms: number;
      tokens: number;
      cost_cny: number | null;
      configured_cost_cny: number;
      unknown_cost_calls: number;
    }[];
    by_prompt_version?: {
      prompt_bundle_version: string;
      calls: number;
      ok_rate: number | null;
      avg_ms: number;
      p95_ms: number | null;
      ttft_p95_ms: number | null;
      cache_hit_rate: number | null;
      configured_cost_cny: number;
    }[];
    by_release_sha?: {
      release_sha: string;
      calls: number;
      ok_rate: number | null;
      avg_ms: number;
      p95_ms: number | null;
      ttft_p95_ms: number | null;
      cache_hit_rate: number | null;
      configured_cost_cny: number;
    }[];
  };
  quality: {
    sessions: number;
    messages: number;
    assistant: { completed: number; failed: number; interrupted: number; generating: number };
    failure_rate: number | null;
    retry_rate: number | null;
  };
  engine: {
    traces: number;
    success_rate: number | null;
    spans: number;
    span_error_rate: number | null;
  };
  trajectory?: {
    router_tiers: Record<string, number>;
    clarification_rate: number | null;
    rag: {
      calls: number;
      empty_rate: number | null;
      abstention_rate: number | null;
      rewrite_rate: number | null;
      avg_ms: number | null;
      p95_ms: number | null;
    };
    react: {
      turns: number;
      avg_rounds: number | null;
      avg_tool_calls: number | null;
      budget_hit_rate: number | null;
      stop_reasons: Record<string, number>;
    };
    tools: {
      tool: string;
      calls: number;
      errors: number;
      error_rate: number;
      truncated_rate: number;
      avg_ms: number;
    }[];
    self_heal_count: number;
    self_heal_by_kind: Record<string, number>;
    compactions: number;
    hitl: {
      total: number;
      approval_rate: number | null;
      by_status: Record<string, number>;
    };
  };
  feedback?: {
    total: number;
    up: number;
    down: number;
    positive_rate: number | null;
    top_reason_tags: { tag: string; count: number }[];
    implicit_negative: Record<string, number>;
  };
  trend: {
    date: string;
    calls: number;
    cost_cny: number | null;
    configured_cost_cny: number;
    unknown_cost_calls: number;
    users: number;
  }[];
  failure_signals: Record<string, unknown>;
}

export interface OpsRecentCall {
  id: number;
  kind: string;
  model: string | null;
  provider: string | null;
  duration_ms: number | null;
  ttft_ms: number | null;
  total_tokens: number | null;
  cost_cny: number | null;
  cost_basis: string | null;
  billing_call_id: string | null;
  ok: boolean;
  error_kind: string | null;
  finish_reason: string | null;
  stream: boolean;
  created_at: string | null;
}

export interface OpsHealthData {
  ok: boolean;
  database: boolean;
  llm: { configured: boolean; model: string | null };
  worker: { last_seen: string | null; age_seconds: number | null; alive: boolean };
  failure_signals: Record<string, unknown>;
}

export interface OpsHttpErrorsData {
  total?: number;
  by_status?: Record<string, number>;
  recent?: unknown[];
  [key: string]: unknown;
}

export interface OpsAlertsData {
  health: string;
  notification_readiness: string;
  monitors: { name?: string; key?: string; observation?: string; detail?: string; [k: string]: unknown }[];
}

export interface DevAutoInsight {
  id: string;
  severity: 'critical' | 'warning' | 'healthy';
  badge: string;
  impact: string;
  headline: string;
  detail: string;
  evidence_tag: string;
  filter_hint: { category?: string; outcome?: string; search?: string };
  related_files: string[];
}

export interface DiagnosticsAnalyticsData {
  generated_at: string;
  window_days: number;
  total_diagnostics: number;
  categories: Record<string, number>;
  user_actions: Record<string, number>;
  available_models: string[];
  exam_funnel: {
    total: number;
    ai_first_pass: number;
    ai_repair_pass: number;
    bank_fallback_pass: number;
    failed: number;
    first_pass_rate: number | null;
    effective_success_rate: number | null;
    bank_fallback_rate: number | null;
    total_ai_questions: number;
    total_bank_questions: number;
    bank_levels: { L1: number; L2: number; L3: number };
    daily_trend: {
      date: string;
      total: number;
      ai_first_pass: number;
      ai_repair_pass: number;
      bank_fallback_pass: number;
      failed: number;
    }[];
  };
  top_error_codes: { code: string; count: number; pct: number | null; latest_at: string | null }[];
  top_failing_fields: { field: string; count: number; pct: number | null }[];
  top_repairs_applied: { repair: string; count: number; pct: number | null }[];
  finish_reasons: { name: string; count: number }[];
  by_model: {
    model: string;
    total: number;
    exam_total: number;
    ai_first_pass: number;
    ai_repair_pass: number;
    bank_fallback_pass: number;
    failed: number;
    first_pass_rate: number | null;
    bank_fallback_rate: number | null;
    avg_duration_ms: number | null;
    avg_ttft_ms: number | null;
    top_error_code: string | null;
  }[];
  by_prompt_version: {
    prompt_bundle_version: string;
    total: number;
    ai_first_pass: number;
    ai_repair_pass: number;
    bank_fallback_pass: number;
    failed: number;
    first_pass_rate: number | null;
    bank_fallback_rate: number | null;
  }[];
  billing_overruns: {
    count: number;
    total_overrun_cny: number;
    max_overrun_cny: number;
    recent: {
      id: number;
      created_at: string | null;
      model: string | null;
      provider: string | null;
      overrun_cny: number | null;
      reserved_cny: number | null;
      actual_cny: number | null;
    }[];
  };
  auto_insights: DevAutoInsight[];
}

export interface DiagnosticListItem {
  id: number;
  created_at: string | null;
  category: string;
  outcome: string;
  severity: string;
  correlation_id: string | null;
  workspace_id: number | null;
  source_task_id: string | null;
  error_code: string | null;
  provider: string | null;
  model: string | null;
  prompt_bundle_version: string | null;
  prompt_sha256: string | null;
  duration_ms: number | null;
  ttft_ms: number | null;
  summary: Record<string, unknown>;
  user_action: string | null;
  user_action_at: string | null;
  has_repro_payload: boolean;
}

export interface DiagnosticDetailData extends DiagnosticListItem {
  base_url: string | null;
  repro_payload: Record<string, unknown>;
  similar_count_14d: number;
  estimated_tokens: number;
  attribution: {
    rule_id: string;
    severity: 'critical' | 'warning' | 'healthy';
    headline: string;
    cause: string;
    suggestion: string;
    related_files: string[];
  };
}

export type ExportTemplateId = 'optimize_prompt' | 'fix_bug' | 'perf_review' | 'billing_audit';

function buildQuery(params: Record<string, string | number | boolean | null | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '' || v === 'all') continue;
    sp.set(k, String(v));
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
}

export const devTelemetryApi = {
  summary: (days: number, signal?: AbortSignal) =>
    api.get<OpsSummaryData>(`/ops/metrics/summary?days=${days}`, signal),
  recentCalls: (limit = 60, signal?: AbortSignal) =>
    api.get<{ items: OpsRecentCall[] }>(`/ops/metrics/recent?limit=${limit}`, signal),
  health: (signal?: AbortSignal) => api.get<OpsHealthData>('/ops/health', signal),
  httpErrors: (signal?: AbortSignal) => api.get<OpsHttpErrorsData>('/ops/http-errors', signal),
  alerts: (signal?: AbortSignal) => api.get<OpsAlertsData>('/ops/alerts', signal),
  analytics: (
    params: { days: number; model?: string; category?: string },
    signal?: AbortSignal,
  ) =>
    api.get<DiagnosticsAnalyticsData>(`/ops/diagnostics/analytics${buildQuery(params)}`, signal),
  listDiagnostics: (
    params: {
      days: number;
      category?: string;
      outcome?: string;
      error_code?: string;
      model?: string;
      search?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ) =>
    api.get<{ total: number; limit: number; offset: number; items: DiagnosticListItem[] }>(
      `/ops/diagnostics${buildQuery(params)}`,
      signal,
    ),
  getDiagnosticDetail: (id: number, signal?: AbortSignal) =>
    api.get<DiagnosticDetailData>(`/ops/diagnostics/${id}`, signal),
  exportBundleText: async (params: {
    format: 'markdown' | 'json';
    days: number;
    include?: string;
    template?: ExportTemplateId;
    model?: string;
    category?: string;
  }): Promise<string> => {
    const blob = await downloadNativeBlob(`/ops/diagnostics/export${buildQuery(params)}`);
    return blob.text();
  },
  exportBundleBlob: (params: {
    format: 'markdown' | 'json';
    days: number;
    include?: string;
    template?: ExportTemplateId;
    model?: string;
    category?: string;
  }): Promise<Blob> =>
    downloadNativeBlob(`/ops/diagnostics/export${buildQuery({ ...params, download: true })}`),
  exportSingleText: async (
    id: number,
    params: {
      format: 'markdown' | 'json' | 'pytest';
      layers?: string;
      include_similar?: boolean;
      include_prompt?: boolean;
    },
  ): Promise<string> => {
    const blob = await downloadNativeBlob(`/ops/diagnostics/${id}/export${buildQuery(params)}`);
    return blob.text();
  },
  exportSingleBlob: (
    id: number,
    params: {
      format: 'markdown' | 'json' | 'pytest';
      layers?: string;
      include_similar?: boolean;
      include_prompt?: boolean;
    },
  ): Promise<Blob> =>
    downloadNativeBlob(
      `/ops/diagnostics/${id}/export${buildQuery({ ...params, download: true })}`,
    ),
  buildBatchExportUrl: (params: {
    format: 'markdown' | 'json';
    days: number;
    include?: string;
    template?: ExportTemplateId;
    model?: string;
    category?: string;
  }): string => `/api/v1/ops/diagnostics/export${buildQuery(params)}`,
  buildSingleExportUrl: (
    id: number,
    params: {
      format: 'markdown' | 'json' | 'pytest';
      layers?: string;
      include_similar?: boolean;
      include_prompt?: boolean;
    },
  ): string => `/api/v1/ops/diagnostics/${id}/export${buildQuery(params)}`,
};

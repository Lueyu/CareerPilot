import { apiBaseUrl, localFetch } from './localTransport';

export type AuthMethod = 'password' | 'oauth' | 'pat';
export type AccountTier = 'standard' | 'developer';

export interface AuthAccountInfo {
  id: number;
  username: string;
  display_name: string;
  is_owner: boolean;
  account_tier?: AccountTier;
  has_password: boolean;
  workspace_id: number;
  workspace_slug: string;
  workspace_name: string;
}

export interface DeveloperTokenItem {
  id: number;
  token?: string;
  token_prefix: string;
  bound_account_id: number | null;
  bound_username?: string | null;
  note: string;
  status: 'ACTIVE' | 'REVOKED' | 'EXPIRED' | string;
  created_at: string | null;
  expires_at: string | null;
  last_used_at?: string | null;
  revoked_at?: string | null;
}

export interface AuthWorkspaceInfo {
  id?: number;
  slug: string;
  name?: string;
  title?: string;
  kind?: string;
  is_demo?: boolean;
}

export interface LinkedIdentity {
  provider: 'google' | 'wechat' | 'github' | string;
  provider_name?: string | null;
  provider_email?: string | null;
  avatar_url?: string | null;
  linked_at?: string | null;
}

export interface OAuthProviderOption {
  id: 'google' | 'wechat' | 'github';
  name: string;
  flow: 'redirect' | 'qr';
  enabled: boolean;
}

export interface AuthProvidersResponse {
  registration_enabled: boolean;
  has_any_account: boolean;
  require_account?: boolean;
  demo_readonly?: boolean;
  invite_code_enabled?: boolean;
  invite_code_required?: boolean;
  oauth: OAuthProviderOption[];
  password_rules: {
    min_length: number;
    max_length: number;
    require_mixed_classes: boolean;
  };
}

export interface AuthSessionResponse {
  authenticated: boolean;
  auth_method: AuthMethod;
  is_owner: boolean;
  account: AuthAccountInfo | null;
  workspace: AuthWorkspaceInfo;
  identities?: LinkedIdentity[];
  recovery_code?: string;
  requires_onboarding?: boolean;
  require_account?: boolean;
  demo_readonly?: boolean;
}

export interface OAuthStartPayload {
  provider: string;
  authorize_url: string;
  state: string;
  expires_in: number;
  flow: 'redirect' | 'qr';
}

export interface LlmPresetModel {
  id: string;
  label?: string;
  input_cny_per_million?: number;
  output_cny_per_million?: number;
}

export interface LlmPresetItem {
  id: string;
  name?: string;
  name_en?: string;
  label?: string;
  provider: string;
  base_url: string;
  default_model: string;
  key_placeholder?: string;
  models: LlmPresetModel[];
  docs_url?: string;
  custom?: boolean;
}

export interface IndustryRoleSuggestion {
  zh: string;
  en: string;
}

export interface IndustryCategoryItem {
  key: string;
  zh_name: string;
  en_name: string;
  zh_desc: string;
  en_desc: string;
  default_practical_format: 'code' | 'case_proposal';
  show_repo_connector: boolean;
  role_suggestions: IndustryRoleSuggestion[];
  focus_directions: IndustryRoleSuggestion[];
}

export interface SeniorityLevelItem {
  id: string;
  zh: string;
  en: string;
  target_level: number;
}

export interface WorkspaceSkillItem {
  id: number;
  skill_id: number;
  key: string;
  name: string;
  description?: string | null;
  weight_pct: number;
  target_level: number;
  sort_order: number;
  is_custom: boolean;
}

export interface StarterPackQuestionItem {
  id: number;
  short_code: string;
  title: string;
  qtype: string;
  format: string;
  difficulty: number;
  skill_key?: string | null;
  skill_name?: string | null;
}

export interface StarterPackPayload {
  status: 'idle' | 'ready' | 'llm_unconfigured' | string;
  cached?: boolean;
  generated_count: number;
  items: StarterPackQuestionItem[];
  message?: string;
}

export interface OnboardingStatePayload {
  onboarding: {
    version: number;
    total_steps?: number;
    steps_status?: Record<string, boolean>;
    wizard_completed_at: string | null;
    wizard_skipped_at: string | null;
    tour_completed_at: string | null;
    tour_skipped_at: string | null;
    checklist_dismissed: boolean;
    focus_domains: string[];
    custom_level_label?: string | null;
    jd_excerpt?: string | null;
    starter_pack_status?: string;
    starter_pack_count?: number;
    should_show_wizard: boolean;
    should_show_tour: boolean;
    show_checklist: boolean;
    account_registered?: boolean;
    experience_imported?: boolean;
    device_paired?: boolean;
    pairing_code?: string | null;
  };
  workspace: {
    id: number;
    slug: string;
    name: string;
    industry_key?: string;
    default_practical_format?: 'code' | 'case_proposal';
    show_repo_connector?: boolean;
    target_role: string;
    target_level: string;
    custom_level_label?: string | null;
    is_demo: boolean;
    has_existing_profile: boolean;
  };
  workspace_skills?: WorkspaceSkillItem[];
  industries?: IndustryCategoryItem[];
  seniority_levels?: SeniorityLevelItem[];
  llm: {
    configured: boolean;
    source: 'byok' | 'owner_default' | 'shared' | 'none' | string;
    provider: string | null;
    base_url: string | null;
    model: string | null;
    daily_limit_cny?: string | null;
    preset_id: string;
    presets: LlmPresetItem[];
  };
  checklist: {
    role_configured: boolean;
    model_ready: boolean;
    first_practice_done: boolean;
    material_or_competency_checked: boolean;
    completed_count: number;
    total_count: number;
  };
}

export interface WorkspaceLlmConfigPayload {
  active: boolean;
  source: 'byok' | 'owner_default' | 'shared' | 'none' | string;
  has_byok: boolean;
  provider: string | null;
  base_url: string | null;
  model: string | null;
  api_key_set: boolean;
  preset_id: string;
  presets: LlmPresetItem[];
  sharing_enabled: boolean;
  daily_limit_cny: string;
}

export interface WorkspaceLlmTestResponse {
  ok: boolean;
  saved: boolean;
  latency_ms: number;
  model?: string | null;
  error?: string;
  config?: WorkspaceLlmConfigPayload;
}

export interface LlmSharingPayload {
  enabled: boolean;
  per_workspace_daily_limit_cny: string;
}

export class AuthRequestError extends Error {
  status: number;
  retryAfterSeconds?: number;
  requestId?: string;
  code?: string;

  constructor(
    status: number,
    message: string,
    opts?: { retryAfterSeconds?: number; requestId?: string; code?: string },
  ) {
    super(message);
    this.name = 'AuthRequestError';
    this.status = status;
    this.retryAfterSeconds = opts?.retryAfterSeconds;
    this.requestId = opts?.requestId;
    this.code = opts?.code;
  }
}

async function authJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await localFetch(path, {
    cache: 'no-store',
    ...init,
    headers: {
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  });
  const requestId = res.headers.get('x-request-id') || undefined;
  const retryHdr = res.headers.get('retry-after');
  const retryFromHeader = retryHdr ? Number.parseInt(retryHdr, 10) : undefined;

  if (!res.ok) {
    let message = `请求失败 (${res.status})`;
    let retryAfterSeconds = Number.isFinite(retryFromHeader) ? retryFromHeader : undefined;
    let code: string | undefined;
    try {
      const payload = await res.json();
      if (typeof payload?.detail === 'string') {
        message = payload.detail;
      } else if (payload?.detail && typeof payload.detail === 'object') {
        message = payload.detail.message || message;
        code = payload.detail.code;
        if (typeof payload.detail.retry_after_seconds === 'number') {
          retryAfterSeconds = payload.detail.retry_after_seconds;
        }
      } else if (payload?.error && typeof payload.error === 'object') {
        message = payload.error.message || message;
        code = payload.error.code;
        if (typeof payload.error.retry_after_seconds === 'number') {
          retryAfterSeconds = payload.error.retry_after_seconds;
        }
      }
    } catch {
      /* fallback message */
    }
    throw new AuthRequestError(res.status, message, { retryAfterSeconds, requestId, code });
  }
  return (await res.json()) as T;
}

export const authApi = {
  providers: () => authJson<AuthProvidersResponse>('/auth/providers'),
  me: () => authJson<AuthSessionResponse>('/auth/me'),
  register: (body: {
    username: string;
    password: string;
    display_name?: string;
    remember_me?: boolean;
    account_tier?: AccountTier;
    developer_token?: string;
    invite_code?: string;
  }) => authJson<AuthSessionResponse>('/auth/register', { method: 'POST', body: JSON.stringify(body) }),
  login: (body: { username: string; password: string; remember_me?: boolean; developer_token?: string }) =>
    authJson<AuthSessionResponse>('/auth/login', { method: 'POST', body: JSON.stringify(body) }),
  patLogin: (body: { workspace: string; token: string }) =>
    authJson<AuthSessionResponse>('/auth/pat-login', { method: 'POST', body: JSON.stringify(body) }),
  claimOwner: (apiToken: string) =>
    authJson<AuthSessionResponse>('/auth/claim-owner', {
      method: 'POST',
      body: JSON.stringify({ api_token: apiToken }),
    }),
  recover: (body: { username: string; recovery_code: string; new_password: string; developer_token?: string }) =>
    authJson<AuthSessionResponse>('/auth/recover', { method: 'POST', body: JSON.stringify(body) }),
  issueDeveloperToken: (body: { note?: string; days?: number; for_username?: string }) =>
    authJson<DeveloperTokenItem>('/auth/developer-tokens', { method: 'POST', body: JSON.stringify(body) }),
  listDeveloperTokens: () => authJson<{ items: DeveloperTokenItem[] }>('/auth/developer-tokens'),
  revokeDeveloperToken: (tokenId: number) =>
    authJson<{ id: number; token_prefix: string; status: string; revoked_at: string }>(
      `/auth/developer-tokens/${encodeURIComponent(String(tokenId))}/revoke`,
      { method: 'POST' },
    ),
  logout: () => authJson<{ signed_out: boolean }>('/auth/logout', { method: 'POST' }),
  changePassword: (body: { current_password?: string; new_password: string }) =>
    authJson<{ updated: boolean; recovery_code?: string | null }>('/auth/password', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  identities: () =>
    authJson<{ linked: LinkedIdentity[]; providers: OAuthProviderOption[] }>('/auth/identities'),
  unlinkIdentity: (provider: string) =>
    authJson<{ unlinked: boolean; provider: string }>(`/auth/identities/${encodeURIComponent(provider)}`, {
      method: 'DELETE',
    }),
  startOAuthJson: (provider: string, intent: 'login' | 'link' = 'login', redirectTo = '/chat') =>
    authJson<OAuthStartPayload>(
      `/auth/oauth/${encodeURIComponent(provider)}/start?format=json&intent=${encodeURIComponent(intent)}&redirect_to=${encodeURIComponent(redirectTo)}`,
    ),
  oauthRedirectUrl: (provider: string, intent: 'login' | 'link' = 'login', redirectTo = '/chat') =>
    `${apiBaseUrl()}/auth/oauth/${encodeURIComponent(provider)}/start?intent=${encodeURIComponent(intent)}&redirect_to=${encodeURIComponent(redirectTo)}`,

  // Onboarding
  onboardingState: () => authJson<OnboardingStatePayload>('/onboarding/state'),
  patchOnboarding: (body: {
    action:
      | 'save_profile'
      | 'mark_experience_imported'
      | 'init_device_pair'
      | 'skip_device_pair'
      | 'complete_wizard'
      | 'skip_wizard'
      | 'complete_tour'
      | 'skip_tour'
      | 'dismiss_checklist'
      | 'mark_competency_visited'
      | 'replay_wizard'
      | 'replay_tour'
      | 'reset_all';
    industry_key?: string;
    target_role?: string;
    target_level?: string;
    custom_level_label?: string | null;
    jd_excerpt?: string | null;
    focus_domains?: string[];
  }) => authJson<OnboardingStatePayload>('/onboarding/state', { method: 'PATCH', body: JSON.stringify(body) }),
  starterPack: () => authJson<StarterPackPayload>('/onboarding/starter-pack'),
  generateStarterPack: (body: { count?: number; force?: boolean } = {}) =>
    authJson<StarterPackPayload>('/onboarding/starter-pack/generate', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Dual-track Workspace LLM
  workspaceLlm: () => authJson<WorkspaceLlmConfigPayload>('/settings/workspace-llm'),
  updateWorkspaceLlm: (body: { provider: string; base_url: string; model: string; api_key: string }) =>
    authJson<WorkspaceLlmConfigPayload>('/settings/workspace-llm', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  deleteWorkspaceLlm: () =>
    authJson<WorkspaceLlmConfigPayload>('/settings/workspace-llm', { method: 'DELETE' }),
  testWorkspaceLlm: (body: {
    provider?: string;
    base_url?: string;
    model?: string;
    api_key?: string;
    save_on_success?: boolean;
  }) =>
    authJson<WorkspaceLlmTestResponse>('/settings/workspace-llm/test', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  llmSharing: () => authJson<LlmSharingPayload>('/settings/llm-sharing'),
  updateLlmSharing: (body: LlmSharingPayload) =>
    authJson<LlmSharingPayload>('/settings/llm-sharing', {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
};

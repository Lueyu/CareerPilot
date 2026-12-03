import { t } from '../i18n';

export const workspaceLogin = false;
export const requiresLocalLogin = false;

function unavailable(): never {
  throw new Error(t('registered.workspaceSessionRequired'));
}

export const apiBaseUrl: () => string = unavailable;
export const localFetch: (path: string, options?: RequestInit) => Promise<Response> = unavailable;
export const beginLocalSession: (slug: string, token: string) => void = unavailable;
export const beginCookieWorkspace: (slug: string, accountId?: number | string | null) => void = unavailable;
export const clearLocalSession: () => void = unavailable;
export const selectLocalWorkspace: (slug: string) => void = unavailable;
export const switchLocalWorkspace: (slug: string) => void = unavailable;
export const localWorkspace: () => string = unavailable;
export const localAccountScope: () => string = () => '';

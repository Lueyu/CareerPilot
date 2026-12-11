import { getLocale } from '../i18n';

const base = import.meta.env?.VITE_API_BASE || 'http://127.0.0.1:8000/api/v1';
const initialWorkspace = import.meta.env?.VITE_WORKSPACE || 'personal';
export const workspaceLogin = import.meta.env?.VITE_AUTH_MODE === 'workspace';
export const requiresLocalLogin = true;

export function apiBaseUrl(): string {
  return base;
}

function storedWorkspace(): string {
  return (
    globalThis.sessionStorage?.getItem?.('cp-login-workspace') ||
    globalThis.localStorage?.getItem?.('cp-workspace') ||
    initialWorkspace
  );
}

function storedAccount(): string {
  return globalThis.sessionStorage?.getItem?.('cp-login-account') || '';
}

function notifySessionChanged() {
  try {
    if (typeof globalThis.window?.dispatchEvent === 'function' && typeof CustomEvent === 'function') {
      globalThis.window.dispatchEvent(new CustomEvent('cp-session-changed'));
    }
  } catch {
    /* ignore non-DOM environments */
  }
}

// Workspace selection via selectLocalWorkspace takes effect on MPA navigation.
// Explicit login (beginLocalSession / beginCookieWorkspace) or SPA switchLocalWorkspace
// updates the active document binding immediately.
let browserWorkspace = typeof window !== 'undefined' ? storedWorkspace() : undefined;
let browserAccount = typeof window !== 'undefined' ? storedAccount() || undefined : undefined;

export function localWorkspace(): string {
  return browserWorkspace ?? storedWorkspace();
}

export function localAccountScope(): string {
  return browserAccount ?? storedAccount();
}

export function beginLocalSession(slug: string, token: string) {
  globalThis.sessionStorage?.setItem?.('cp-login-workspace', slug);
  if (token) {
    globalThis.sessionStorage?.setItem?.('cp-login-token', token);
    globalThis.sessionStorage?.setItem?.('cp-login-account', 'pat');
    globalThis.localStorage?.setItem?.('ib-has-session-v3', '1');
    browserAccount = 'pat';
  } else {
    globalThis.sessionStorage?.removeItem?.('cp-login-token');
    globalThis.sessionStorage?.removeItem?.('cp-login-account');
    globalThis.localStorage?.removeItem?.('ib-has-session-v3');
    browserAccount = undefined;
  }
  globalThis.localStorage?.setItem?.('cp-workspace', slug);
  browserWorkspace = slug;
  notifySessionChanged();
}

export function beginCookieWorkspace(slug: string, accountId?: number | string | null) {
  const acct = accountId != null && String(accountId) !== '' ? String(accountId) : 'cookie';
  globalThis.sessionStorage?.setItem?.('cp-login-workspace', slug);
  globalThis.sessionStorage?.removeItem?.('cp-login-token');
  globalThis.sessionStorage?.setItem?.('cp-login-account', acct);
  globalThis.localStorage?.setItem?.('cp-workspace', slug);
  globalThis.localStorage?.setItem?.('ib-has-session-v3', '1');
  browserWorkspace = slug;
  browserAccount = acct;
  notifySessionChanged();
}

export function clearLocalSession() {
  globalThis.sessionStorage?.removeItem?.('cp-login-workspace');
  globalThis.sessionStorage?.removeItem?.('cp-login-token');
  globalThis.sessionStorage?.removeItem?.('cp-login-account');
  globalThis.localStorage?.removeItem?.('cp-workspace');
  globalThis.localStorage?.removeItem?.('ib-has-session-v3');
  browserWorkspace = undefined;
  browserAccount = undefined;
  notifySessionChanged();
}

export function selectLocalWorkspace(slug: string) {
  globalThis.localStorage?.setItem?.('cp-workspace', slug);
  globalThis.sessionStorage?.setItem?.('cp-login-workspace', slug);
}

export function switchLocalWorkspace(slug: string) {
  globalThis.localStorage?.setItem?.('cp-workspace', slug);
  globalThis.sessionStorage?.setItem?.('cp-login-workspace', slug);
  browserWorkspace = slug;
  notifySessionChanged();
}

export function localFetch(path: string, options: RequestInit = {}) {
  const acct = localAccountScope();
  const isCookieSession = Boolean(acct && acct !== 'pat');
  const tokenHeader: Record<string, string> = isCookieSession
    ? {}
    : { 'X-Api-Token': globalThis.sessionStorage?.getItem?.('cp-login-token') || '' };

  return fetch(base + path, {
    credentials: 'include',
    ...options,
    headers: {
      ...tokenHeader,
      'X-Workspace': localWorkspace(),
      'Accept-Language': getLocale(),
      ...options.headers,
    },
  });
}

import { useState, type FormEvent } from 'react';
import { authApi, AuthRequestError, type AuthSessionResponse } from '../../api/auth';
import { useLocale } from '../../i18n';
import { Icon } from '../kit/Icon';

const PRESET_SLUGS = ['personal', 'demo'] as const;

interface DeveloperPatViewProps {
  onAuthenticated: (resp: AuthSessionResponse, rawToken: string) => void;
  onBack: () => void;
}

export default function DeveloperPatView({ onAuthenticated, onBack }: DeveloperPatViewProps) {
  const english = useLocale() === 'en';
  const text = (zh: string, en: string) => (english ? en : zh);

  const [preset, setPreset] = useState<'personal' | 'demo' | 'custom'>('personal');
  const [customSlug, setCustomSlug] = useState('');
  const [token, setToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ message: string; requestId?: string } | null>(null);

  const effectiveSlug = preset === 'custom' ? customSlug.trim() : preset;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const cleanToken = token.replace(/[\r\n\s]+/g, '').trim();
    if (!effectiveSlug || !cleanToken) {
      setError({ message: text('请填写工作区标识与个人访问令牌。', 'Please provide both workspace slug and token.') });
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const resp = await authApi.patLogin({ workspace: effectiveSlug, token: cleanToken });
      setToken('');
      onAuthenticated(resp, cleanToken);
    } catch (err) {
      if (err instanceof AuthRequestError) {
        setError({ message: err.message, requestId: err.requestId });
      } else {
        setError({
          message:
            err instanceof Error
              ? err.message
              : text('令牌校验失败，请检查是否已过期或拼写有误。', 'Token verification failed.'),
        });
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className="cp-auth-card"
      aria-label={text('开发者令牌登录', 'Developer PAT sign in')}
      data-testid="cp-pat-view"
    >
      <div className="cp-auth-card-head">
        <h2>{text('开发者令牌登录（PAT）', 'Developer access token')}</h2>
        <p>
          {text(
            '兼容离线签发的本地管理令牌，自动建立受限浏览器会话。',
            'Sign in with an offline-enrolled local credential token (CLI & script compatible).',
          )}
        </p>
      </div>

      <form className="cp-auth-form" onSubmit={handleSubmit} noValidate>
        <div className="cp-auth-field">
          <div className="cp-auth-label-row">
            {preset === 'custom' ? (
              <label htmlFor="cp-pat-ws">{text('目标工作区', 'Target workspace')}</label>
            ) : (
              <span id="cp-pat-ws-label" className="cp-auth-field-label">
                {text('目标工作区', 'Target workspace')}
              </span>
            )}
          </div>
          <div
            className="cp-auth-ws-pills"
            role="group"
            aria-labelledby={preset === 'custom' ? undefined : 'cp-pat-ws-label'}
            aria-label={preset === 'custom' ? text('快捷工作区', 'Workspace presets') : undefined}
          >
            {PRESET_SLUGS.map((slug) => (
              <button
                key={slug}
                type="button"
                aria-pressed={preset === slug}
                className={`cp-auth-ws-pill${preset === slug ? ' is-active' : ''}`}
                onClick={() => setPreset(slug)}
              >
                {slug}
              </button>
            ))}
            <button
              type="button"
              aria-pressed={preset === 'custom'}
              className={`cp-auth-ws-pill${preset === 'custom' ? ' is-active' : ''}`}
              onClick={() => setPreset('custom')}
            >
              {text('自定义 slug…', 'Custom slug…')}
            </button>
          </div>

          {preset === 'custom' && (
            <input
              id="cp-pat-ws"
              type="text"
              required
              className="cp-auth-input is-mono"
              placeholder="my-workspace"
              value={customSlug}
              onChange={(e) => setCustomSlug(e.target.value)}
            />
          )}
        </div>

        <div className="cp-auth-field">
          <div className="cp-auth-label-row">
            <label htmlFor="cp-pat-token">{text('Personal Access Token', 'Personal Access Token')}</label>
            <span className="cp-auth-inline-hint">{text('自动清理首尾空格/换行', 'Auto-trims whitespace')}</span>
          </div>
          <div className="cp-auth-input-wrap">
            <input
              id="cp-pat-token"
              type={showToken ? 'text' : 'password'}
              required
              autoComplete="off"
              className="cp-auth-input is-mono has-trailing"
              placeholder="cp_live_••••••••••••••••••••"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
            <button
              type="button"
              className="cp-auth-eye-btn"
              aria-pressed={showToken}
              onClick={() => setShowToken((v) => !v)}
              aria-label={showToken ? text('隐藏令牌', 'Hide token') : text('显示令牌', 'Show token')}
            >
              <span key={showToken ? 'eye-off' : 'eye'} className="cp-auth-icon-swap">
                <Icon name={showToken ? 'eye-off' : 'eye'} size={16} />
              </span>
            </button>
          </div>
        </div>

        <details className="cp-auth-cli-details">
          <summary>{text('如何离线签发本地访问令牌？', 'How to issue a local access token?')}</summary>
          <code>python personal_credentials.py issue --owner</code>
        </details>

        <div className="cp-auth-submit-zone">
          <div className={`cp-auth-alert-slot cp-auth-collapse${error ? ' is-open' : ''}`} aria-live="polite">
            <div className="cp-auth-collapse-inner cp-auth-collapse-inner--alert">
              {error && (
                <div className="cp-auth-alert" role="alert">
                  <div className="cp-auth-alert-title">
                    <Icon name="alert" size={15} />
                    <span>{error.message}</span>
                  </div>
                  {error.requestId && <div className="cp-auth-alert-meta">req_{error.requestId.slice(0, 10)}</div>}
                </div>
              )}
            </div>
          </div>

          <button type="submit" className="cp-auth-primary-btn" disabled={busy} aria-busy={busy || undefined}>
            {busy && <span className="cp-auth-spinner" aria-hidden="true" />}
            <span>
              {busy ? text('正在校验令牌…', 'Verifying token…') : text('验证令牌并进入工作区 →', 'Verify token & continue →')}
            </span>
          </button>
        </div>
      </form>

      <button type="button" className="cp-auth-secondary-btn" disabled={busy} onClick={onBack}>
        {text('← 返回账号密码登录', '← Back to account sign in')}
      </button>
    </section>
  );
}

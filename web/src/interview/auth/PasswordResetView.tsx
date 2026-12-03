import { useState, type FormEvent } from 'react';
import { authApi, AuthRequestError, type AuthSessionResponse } from '../../api/auth';
import { useLocale } from '../../i18n';
import { Icon } from '../kit/Icon';
import { evaluatePasswordStrength } from './AccountForm';
import { EyeToggleIcon } from './OAuthIcons';

interface PasswordResetViewProps {
  onRecovered: (resp: AuthSessionResponse) => void;
  onBack: () => void;
}

export default function PasswordResetView({ onRecovered, onBack }: PasswordResetViewProps) {
  const english = useLocale() === 'en';
  const text = (zh: string, en: string) => (english ? en : zh);

  const [username, setUsername] = useState('');
  const [recoveryCode, setRecoveryCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [devToken, setDevToken] = useState('');
  const [needDevToken, setNeedDevToken] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const strength = evaluatePasswordStrength(newPassword);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError(null);
    if (newPassword.length < 8) {
      setError(text('新密码至少需要 8 位字符。', 'New password must be at least 8 characters.'));
      return;
    }
    setBusy(true);
    try {
      const resp = await authApi.recover({
        username: username.trim(),
        recovery_code: recoveryCode.trim(),
        new_password: newPassword,
        ...(devToken.trim() ? { developer_token: devToken.trim() } : {}),
      });
      setNewPassword('');
      setDevToken('');
      onRecovered(resp);
    } catch (err) {
      if (err instanceof AuthRequestError && (err.code?.startsWith('DEV_TOKEN') || err.message.includes('开发者'))) {
        setNeedDevToken(true);
      }
      setError(
        err instanceof AuthRequestError
          ? err.message
          : text('恢复失败，请检查用户名与 32 位恢复码。', 'Recovery failed. Check username and 32-char recovery code.'),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="cp-auth-card" aria-label={text('恢复码重置密码', 'Reset password with recovery code')}>
      <div className="cp-auth-card-head">
        <h2>{text('使用恢复码重置密码', 'Reset password with recovery code')}</h2>
        <p>
          {text(
            '重置后将自动轮换新的 32 位恢复码，并强制注销其他已登录设备。',
            'Rotates your 32-char recovery code and signs out all other active devices.',
          )}
        </p>
      </div>

      <form className="cp-auth-form" onSubmit={handleSubmit} noValidate>
        <div className="cp-auth-field">
          <div className="cp-auth-label-row">
            <label htmlFor="cp-reset-user">{text('用户名', 'Username')}</label>
          </div>
          <input
            id="cp-reset-user"
            type="text"
            required
            autoComplete="username"
            className="cp-auth-input"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="lueyu"
          />
        </div>

        <div className="cp-auth-field">
          <div className="cp-auth-label-row">
            <label htmlFor="cp-reset-code">{text('32 位安全恢复码', '32-character recovery code')}</label>
          </div>
          <input
            id="cp-reset-code"
            type="text"
            required
            className="cp-auth-input is-mono"
            value={recoveryCode}
            onChange={(e) => setRecoveryCode(e.target.value)}
            placeholder="XXXX-XXXX-XXXX-XXXX-..."
          />
        </div>

        <div className="cp-auth-field">
          <div className="cp-auth-label-row">
            <label htmlFor="cp-reset-pw">{text('设置新密码（≥8 位）', 'New password (8+ chars)')}</label>
          </div>
          <div className="cp-auth-input-wrap">
            <input
              id="cp-reset-pw"
              type={showPw ? 'text' : 'password'}
              required
              autoComplete="new-password"
              className="cp-auth-input has-trailing"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="••••••••"
            />
            <button
              type="button"
              className="cp-auth-eye-btn"
              onClick={() => setShowPw((v) => !v)}
              aria-label={showPw ? text('隐藏密码', 'Hide password') : text('显示密码', 'Show password')}
            >
              <EyeToggleIcon hidden={!showPw} />
            </button>
          </div>
          <div className="cp-auth-strength">
            <div className="cp-auth-strength-bars" aria-hidden="true">
              {[1, 2, 3].map((idx) => (
                <span
                  key={idx}
                  className={`cp-auth-strength-seg${
                    strength.tier >= idx
                      ? strength.tier === 1
                        ? ' is-weak'
                        : strength.tier === 2
                          ? ' is-good'
                          : ' is-strong'
                      : ''
                  }`}
                />
              ))}
            </div>
            <span className="cp-auth-strength-note">{text(strength.zh, strength.en)}</span>
          </div>
        </div>

        {needDevToken && (
          <div className="cp-auth-field cp-auth-dev-token-box">
            <div className="cp-auth-label-row">
              <label htmlFor="cp-reset-dev-tok">{text('开发者授权令牌', 'Developer access token')}</label>
            </div>
            <input
              id="cp-reset-dev-tok"
              type="password"
              required
              className="cp-auth-input is-mono"
              value={devToken}
              onChange={(e) => setDevToken(e.target.value)}
              placeholder="cp_dev_live_XXXX-XXXX-XXXX-XXXX-XXXX"
            />
          </div>
        )}

        {error && (
          <div className="cp-auth-alert" role="alert">
            <div className="cp-auth-alert-title">
              <Icon name="alert" size={15} />
              <span>{error}</span>
            </div>
          </div>
        )}

        <button type="submit" className="cp-auth-primary-btn" disabled={busy}>
          {busy ? text('正在验证…', 'Verifying…') : text('验证并重置密码 →', 'Verify & reset password →')}
        </button>
      </form>

      <button type="button" className="cp-auth-secondary-btn" onClick={onBack}>
        {text('← 返回账号密码登录', '← Back to sign in')}
      </button>
    </section>
  );
}

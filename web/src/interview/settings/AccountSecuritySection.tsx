import { useEffect, useState, type FormEvent } from 'react';
import {
  authApi,
  type DeveloperTokenItem,
  type LinkedIdentity,
  type LlmSharingPayload,
  type OAuthProviderOption,
  type WorkspaceLlmConfigPayload,
} from '../../api/auth';
import { getWorkspace } from '../../api/client';
import { beginCookieWorkspace } from '../../api/localTransport';
import { useWorkspaceSession } from '../../components/WorkspaceLogin';
import { useLocale } from '../../i18n';
import { Icon } from '../kit/Icon';
import { GitHubBrandIcon, GoogleBrandIcon, WeChatBrandIcon } from '../auth/OAuthIcons';
import WeChatQrModal from '../auth/WeChatQrModal';
import { useOnboarding } from '../onboarding/OnboardingContext';

export default function AccountSecuritySection() {
  const english = useLocale() === 'en';
  const text = (zh: string, en: string) => (english ? en : zh);
  const {
    account,
    isOwner,
    accountTier,
    activeWorkspace,
    authMethod,
    canSignOut,
    signOut,
    refreshSession,
  } = useWorkspaceSession();
  const { replayWizard, replayTour } = useOnboarding();
  const effectiveTier = accountTier ?? account?.account_tier ?? 'standard';
  const currentWorkspace = activeWorkspace || getWorkspace();

  const [linked, setLinked] = useState<LinkedIdentity[]>([]);
  const [providers, setProviders] = useState<OAuthProviderOption[]>([]);
  const [wechatLinkOpen, setWechatLinkOpen] = useState(false);

  // Explicit Owner claim state
  const [claimToken, setClaimToken] = useState('');
  const [claimBusy, setClaimBusy] = useState(false);
  const [claimMessage, setClaimMessage] = useState<{ ok: boolean; text: string } | null>(null);

  // Password change state
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [pwBusy, setPwBusy] = useState(false);
  const [pwMessage, setPwMessage] = useState<{ ok: boolean; text: string } | null>(null);

  // Owner shared-LLM toggle state
  const [sharing, setSharing] = useState<LlmSharingPayload | null>(null);
  const [sharingBusy, setSharingBusy] = useState(false);

  // Owner Developer Access Tokens state
  const [devTokens, setDevTokens] = useState<DeveloperTokenItem[]>([]);
  const [devNote, setDevNote] = useState('');
  const [devDays, setDevDays] = useState(90);
  const [newlyMintedToken, setNewlyMintedToken] = useState<string | null>(null);
  const [devBusy, setDevBusy] = useState(false);

  // Non-owner workspace BYOK state
  const [wsLlm, setWsLlm] = useState<WorkspaceLlmConfigPayload | null>(null);
  const [byokProvider, setByokProvider] = useState('deepseek');
  const [byokUrl, setByokUrl] = useState('https://api.deepseek.com/v1');
  const [byokModel, setByokModel] = useState('deepseek-chat');
  const [byokKey, setByokKey] = useState('');
  const [byokStatus, setByokStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [byokBusy, setByokBusy] = useState(false);

  useEffect(() => {
    void authApi
      .identities()
      .then((res) => {
        setLinked(res.linked);
        setProviders(res.providers);
      })
      .catch(() => undefined);

    if (isOwner) {
      void authApi.llmSharing().then(setSharing).catch(() => undefined);
      void authApi
        .listDeveloperTokens()
        .then((res) => setDevTokens(Array.isArray(res?.items) ? res.items : []))
        .catch(() => undefined);
    } else {
      void authApi
        .workspaceLlm()
        .then((res) => {
          setWsLlm(res);
          if (res.provider) setByokProvider(res.provider);
          if (res.base_url) setByokUrl(res.base_url);
          if (res.model) setByokModel(res.model);
        })
        .catch(() => undefined);
    }
  }, [isOwner]);

  async function handleChangePassword(e: FormEvent) {
    e.preventDefault();
    if (pwBusy) return;
    setPwBusy(true);
    setPwMessage(null);
    try {
      const res = await authApi.changePassword({
        current_password: account?.has_password ? currentPassword : undefined,
        new_password: newPassword,
      });
      setCurrentPassword('');
      setNewPassword('');
      setPwMessage({
        ok: true,
        text: res.recovery_code
          ? text(
              `密码已设置，已同步生成恢复码：${res.recovery_code}（已注销其他设备）`,
              `Password saved. Recovery code: ${res.recovery_code} (other devices signed out)`,
            )
          : text('密码已更新，并已自动注销其他设备会话。', 'Password updated and other sessions signed out.'),
      });
      await refreshSession();
    } catch (err) {
      setPwMessage({
        ok: false,
        text: err instanceof Error ? err.message : text('修改密码失败。', 'Failed to update password.'),
      });
    } finally {
      setPwBusy(false);
    }
  }

  async function handleUnlink(provider: string) {
    try {
      await authApi.unlinkIdentity(provider);
      const next = await authApi.identities();
      setLinked(next.linked);
      await refreshSession();
    } catch (err) {
      setPwMessage({
        ok: false,
        text: err instanceof Error ? err.message : text('解绑失败。', 'Unlink failed.'),
      });
    }
  }

  async function handleToggleSharing(enabled: boolean) {
    if (!sharing || sharingBusy) return;
    setSharingBusy(true);
    try {
      const next = await authApi.updateLlmSharing({
        enabled,
        per_workspace_daily_limit_cny: sharing.per_workspace_daily_limit_cny,
      });
      setSharing(next);
    } finally {
      setSharingBusy(false);
    }
  }

  async function handleSaveByok(e: FormEvent) {
    e.preventDefault();
    if (byokBusy || !byokKey.trim()) return;
    setByokBusy(true);
    setByokStatus(null);
    try {
      const res = await authApi.testWorkspaceLlm({
        provider: byokProvider,
        base_url: byokUrl.trim(),
        model: byokModel.trim(),
        api_key: byokKey.trim(),
        save_on_success: true,
      });
      if (res.ok) {
        setByokKey('');
        if (res.config) setWsLlm(res.config);
        setByokStatus({
          ok: true,
          text: text(`已测通并加密保存（${res.latency_ms}ms）`, `Verified & encrypted (${res.latency_ms}ms)`),
        });
      } else {
        setByokStatus({ ok: false, text: res.error || text('连接失败。', 'Test failed.') });
      }
    } catch (err) {
      setByokStatus({ ok: false, text: err instanceof Error ? err.message : text('保存失败。', 'Save failed.') });
    } finally {
      setByokBusy(false);
    }
  }

  async function handleClaimOwner(e?: { preventDefault?: () => void }) {
    e?.preventDefault?.();
    if (claimBusy) return;
    const trimmed = claimToken.trim();
    if (!trimmed) {
      setClaimMessage({
        ok: false,
        text: text('请输入服务端配置的 API_TOKEN。', 'Please enter the server API_TOKEN.'),
      });
      return;
    }
    setClaimBusy(true);
    setClaimMessage(null);
    try {
      const resp = await authApi.claimOwner(trimmed);
      setClaimToken('');
      beginCookieWorkspace(resp.workspace.slug, resp.account?.id ?? account?.id ?? null);
      await refreshSession();
      if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
        window.dispatchEvent(new CustomEvent('interview-context-changed'));
      }
      setClaimMessage({
        ok: true,
        text: text(
          `已成功认领实例管理员（Owner），并已切换至 ${resp.workspace.slug} 工作区。`,
          `Successfully claimed Owner privileges and switched to ${resp.workspace.slug}.`,
        ),
      });
    } catch (err) {
      setClaimMessage({
        ok: false,
        text: err instanceof Error ? err.message : text('认领失败，请核对 API_TOKEN。', 'Owner claim failed.'),
      });
    } finally {
      setClaimBusy(false);
    }
  }

  function renderIcon(id: string) {
    if (id === 'google') return <GoogleBrandIcon />;
    if (id === 'wechat') return <WeChatBrandIcon />;
    return <GitHubBrandIcon />;
  }

  return (
    <div className="cp-sec-grid" data-testid="cp-account-security-section">
      {/* 1. Onboarding & Product Tour Replay */}
      <section className="ia-settings-card">
        <div className="ia-settings-card-head">
          <h2>{text('新手向导与界面导览', 'Onboarding & Product Tour')}</h2>
          <p>
            {text(
              '随时重新体验 60 秒工作区校准向导或 5 步聚光灯交互导览。',
              'Replay the 60-second setup wizard or the 5-step interactive spotlight tour anytime.',
            )}
          </p>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
          <button type="button" className="cp-auth-secondary-btn" onClick={() => void replayWizard()}>
            <Icon name="sparkles" size={14} />
            <span>{text('重新体验 60 秒就绪向导', 'Replay 60s setup wizard')}</span>
          </button>
          <button type="button" className="cp-auth-secondary-btn" onClick={() => void replayTour()}>
            <Icon name="target" size={14} />
            <span>{text('重播 5 步界面导览', 'Replay 5-step tour')}</span>
          </button>
        </div>
      </section>

      {/* 2. Account Identity, Password & Linked OAuth Providers */}
      <section className="ia-settings-card">
        <div className="ia-settings-card-head">
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
            <h2 style={{ margin: 0 }}>{text('账号安全与第三方绑定', 'Account Security & Connected Platforms')}</h2>
            <span
              className="cp-sec-oauth-pill is-linked"
              data-testid="cp-account-tier-badge"
              style={{ fontSize: 12, padding: '2px 8px' }}
            >
              {isOwner
                ? text('实例管理员 Owner', 'Instance Owner')
                : effectiveTier === 'developer'
                  ? text('开发者 Developer', 'Developer')
                  : text('普通用户 Standard', 'Standard')}
            </span>
          </div>
          <p>
            {account
              ? text(
                  `当前登录：${account.username}${account.is_owner ? '（管理员 Owner）' : ''} · 会话方式：${authMethod}`,
                  `Signed in as ${account.username}${account.is_owner ? ' (Owner)' : ''} · Method: ${authMethod}`,
                )
              : text('当前为开发者 PAT 令牌会话。', 'Signed in via Developer Personal Access Token.')}
          </p>
          <p
            data-testid="cp-tenant-isolation-summary"
            style={{ fontSize: 12, color: 'var(--cp-text-muted)', marginTop: 4 }}
          >
            {text(
              `租户物理隔离已启用 · 当前激活空间：${currentWorkspace}（单账号最多 3 个自有空间，跨账号 100% 物理隔离）`,
              `Physical tenant isolation active · Workspace: ${currentWorkspace} (up to 3 private workspaces per account)`,
            )}
          </p>
        </div>

        {isOwner && claimMessage?.ok && (
          <div role="status" className="cp-ob-prefill-banner" style={{ marginBottom: 12 }}>
            <span>{claimMessage.text}</span>
          </div>
        )}

        {account && (
          <>
            <div className="cp-sec-oauth-list">
              {providers.map((p) => {
                const match = linked.find((l) => l.provider === p.id);
                return (
                  <div key={p.id} className={`cp-sec-oauth-pill${match ? ' is-linked' : ''}`}>
                    {renderIcon(p.id)}
                    <span>
                      {p.id === 'wechat' ? text('微信', 'WeChat') : p.name}
                      {match ? ` · ${match.provider_name || text('已绑定', 'Linked')}` : ''}
                    </span>
                    {match ? (
                      <button
                        type="button"
                        className="cp-auth-link-btn"
                        style={{ color: 'inherit', marginLeft: 4 }}
                        onClick={() => void handleUnlink(p.id)}
                      >
                        {text('解绑', 'Unlink')}
                      </button>
                    ) : p.enabled ? (
                      <button
                        type="button"
                        className="cp-auth-link-btn"
                        style={{ marginLeft: 4 }}
                        onClick={() => {
                          if (p.id === 'wechat') setWechatLinkOpen(true);
                          else window.location.assign(authApi.oauthRedirectUrl(p.id, 'link', '/settings'));
                        }}
                      >
                        {text('绑定', 'Link')}
                      </button>
                    ) : (
                      <span style={{ fontSize: 11, color: 'var(--cp-text-muted)' }}>
                        {text('未配置密钥', 'Not configured')}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>

            <form className="cp-auth-form" onSubmit={handleChangePassword} style={{ maxWidth: 460 }}>
              {account.has_password && (
                <div className="cp-auth-field">
                  <div className="cp-auth-label-row">
                    <label htmlFor="cp-sec-cur-pw">{text('当前密码', 'Current password')}</label>
                  </div>
                  <input
                    id="cp-sec-cur-pw"
                    type="password"
                    required
                    className="cp-auth-input"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                  />
                </div>
              )}
              <div className="cp-auth-field">
                <div className="cp-auth-label-row">
                  <label htmlFor="cp-sec-new-pw">
                    {account.has_password
                      ? text('新密码（≥8 位，修改后注销其他设备）', 'New password (8+ chars, signs out other devices)')
                      : text('补设登录密码（≥8 位）', 'Set a password (8+ chars)')}
                  </label>
                </div>
                <input
                  id="cp-sec-new-pw"
                  type="password"
                  required
                  className="cp-auth-input"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
              </div>
              {pwMessage && (
                <div
                  role={pwMessage.ok ? 'status' : 'alert'}
                  className={pwMessage.ok ? 'cp-ob-prefill-banner' : 'cp-auth-alert'}
                >
                  <span>{pwMessage.text}</span>
                </div>
              )}
              <div style={{ display: 'flex', gap: 10 }}>
                <button type="submit" className="cp-auth-secondary-btn" disabled={pwBusy}>
                  {pwBusy ? text('保存中…', 'Saving…') : text('更新密码', 'Update password')}
                </button>
                {canSignOut && (
                  <button type="button" className="cp-auth-secondary-btn" onClick={signOut}>
                    {text('安全退出登录', 'Sign out')}
                  </button>
                )}
              </div>
            </form>
          </>
        )}
      </section>

      {/* 2.5 Explicit Owner Claim Gate (non-owner Cookie accounts only) */}
      {!isOwner && account !== null && (
        <section className="ia-settings-card" data-testid="cp-claim-owner-card">
          <div className="ia-settings-card-head">
            <h2>{text('实例管理员（Owner）显式认领门禁', 'Explicit Instance Owner Claim Gate')}</h2>
            <p>
              {text(
                '公网注册默认不自动授予管理员权限。若你是本实例部署者，请输入服务端环境变量配置的 API_TOKEN 显式认领 Owner 身份并接管 personal 工作区。',
                'Public sign-ups never auto-claim Owner rights. Enter the server API_TOKEN to explicitly claim Owner privileges and take over the personal workspace.',
              )}
            </p>
          </div>
          <form className="cp-auth-form" onSubmit={(e) => void handleClaimOwner(e)} style={{ maxWidth: 460 }}>
            <div className="cp-auth-field">
              <div className="cp-auth-label-row">
                <label htmlFor="cp-claim-owner-token">{text('服务端 API_TOKEN', 'Server API_TOKEN')}</label>
              </div>
              <input
                id="cp-claim-owner-token"
                data-testid="cp-claim-owner-input"
                type="password"
                autoComplete="off"
                className="cp-auth-input is-mono"
                placeholder={text('粘贴服务端配置的 API_TOKEN', 'Paste server API_TOKEN')}
                value={claimToken}
                onChange={(e) => setClaimToken(e.target.value)}
              />
            </div>
            {claimMessage && (
              <div
                role={claimMessage.ok ? 'status' : 'alert'}
                className={claimMessage.ok ? 'cp-ob-prefill-banner' : 'cp-auth-alert'}
              >
                <span>{claimMessage.text}</span>
              </div>
            )}
            <div style={{ display: 'flex', gap: 10 }}>
              <button
                type="button"
                data-testid="cp-claim-owner-btn"
                className="cp-auth-secondary-btn"
                disabled={claimBusy}
                onClick={(e) => void handleClaimOwner(e)}
              >
                {claimBusy ? text('验证认领中…', 'Verifying…') : text('验证并认领 Owner', 'Verify & Claim Owner')}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* 3. Owner Shared Default Model Policy OR Member BYOK Section */}
      {isOwner && sharing && (
        <section className="ia-settings-card">
          <div className="ia-settings-card-head">
            <h2>{text('多用户共享默认模型策略（Owner 专属）', 'Shared Default Model Policy (Owner)')}</h2>
            <p>
              {text(
                '开启后，其他新注册用户无需自备 API Key 即可体验你配置好的全局默认模型（受单工作区日预算上限保护）。',
                'Allow newly registered users to share your configured default model under a per-workspace daily budget cap.',
              )}
            </p>
          </div>
          <label className="cp-auth-checkbox-label" style={{ fontSize: 13 }}>
            <input
              type="checkbox"
              checked={sharing.enabled}
              disabled={sharingBusy}
              onChange={(e) => void handleToggleSharing(e.target.checked)}
            />
            <span>
              {text(
                `允许其他工作区共享默认模型（单工作区日上限 ¥${sharing.per_workspace_daily_limit_cny}）`,
                `Enable shared default model for other workspaces (¥${sharing.per_workspace_daily_limit_cny}/day cap)`,
              )}
            </span>
          </label>
        </section>
      )}

      {!isOwner && wsLlm && (
        <section className="ia-settings-card">
          <div className="ia-settings-card-head">
            <h2>{text('当前工作区专属模型（BYOK）', 'Workspace Private Model (BYOK)')}</h2>
            <p>
              {wsLlm.source === 'byok'
                ? text(`当前使用专属 BYOK（${wsLlm.model}），覆盖实例共享模型。`, `Active: Private BYOK (${wsLlm.model}).`)
                : wsLlm.source === 'shared'
                  ? text(`当前使用共享默认模型（${wsLlm.model} · 日额度 ¥${wsLlm.daily_limit_cny}）。`, `Active: Shared default (${wsLlm.model}).`)
                  : text('当前尚未配置可用模型，粘贴你的 API Key 即可使用。', 'No active model yet. Paste your own API key below.')}
            </p>
          </div>
          <form className="cp-auth-form" onSubmit={handleSaveByok} style={{ maxWidth: 540 }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <input
                type="text"
                className="cp-auth-input is-mono"
                value={byokProvider}
                onChange={(e) => setByokProvider(e.target.value)}
                placeholder="deepseek"
              />
              <input
                type="text"
                className="cp-auth-input is-mono"
                value={byokModel}
                onChange={(e) => setByokModel(e.target.value)}
                placeholder="deepseek-chat"
              />
            </div>
            <input
              type="url"
              className="cp-auth-input is-mono"
              value={byokUrl}
              onChange={(e) => setByokUrl(e.target.value)}
              placeholder="https://api.deepseek.com/v1"
            />
            <input
              type="password"
              className="cp-auth-input is-mono"
              value={byokKey}
              onChange={(e) => setByokKey(e.target.value)}
              placeholder="sk-••••••••••••••••••••"
            />
            {byokStatus && (
              <div className={byokStatus.ok ? 'cp-ob-prefill-banner' : 'cp-auth-alert'}>
                <span>{byokStatus.text}</span>
              </div>
            )}
            <div style={{ display: 'flex', gap: 10 }}>
              <button type="submit" className="cp-auth-secondary-btn" disabled={byokBusy}>
                {byokBusy ? text('测通保存中…', 'Testing…') : text('测通并加密保存', 'Test & save key')}
              </button>
              {wsLlm.has_byok && (
                <button
                  type="button"
                  className="cp-auth-secondary-btn"
                  onClick={() => void authApi.deleteWorkspaceLlm().then(setWsLlm)}
                >
                  {text('清除专属密钥', 'Clear BYOK key')}
                </button>
              )}
            </div>
          </form>
        </section>
      )}

      {isOwner && (
        <section className="ia-settings-card">
          <div className="ia-settings-card-head">
            <h2>{text('开发者授权令牌签发与吊销（Owner 专属）', 'Developer Access Tokens (Owner Only)')}</h2>
            <p>
              {text(
                '签发高熵令牌 (cp_dev_live_...) 供开发者账号注册与登录以解锁知识库工程透视台。吊销后对应开发者会话立即失效。',
                'Issue high-entropy tokens (cp_dev_live_...) for Developer accounts. Revoking immediately invalidates bound sessions.',
              )}
            </p>
          </div>
          <form
            className="cp-auth-form"
            style={{ maxWidth: 620 }}
            onSubmit={async (e) => {
              e.preventDefault();
              if (devBusy) return;
              setDevBusy(true);
              try {
                const created = await authApi.issueDeveloperToken({ note: devNote.trim(), days: devDays });
                setNewlyMintedToken(created.token || null);
                setDevNote('');
                const refreshed = await authApi.listDeveloperTokens();
                setDevTokens(refreshed.items);
              } finally {
                setDevBusy(false);
              }
            }}
          >
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 120px auto', gap: 10 }}>
              <input
                type="text"
                className="cp-auth-input"
                value={devNote}
                onChange={(e) => setDevNote(e.target.value)}
                placeholder={text('备注用途（例如：本地 RAG 调优账号）', 'Note (e.g. Local RAG tuning)')}
              />
              <input
                type="number"
                min={1}
                max={365}
                className="cp-auth-input is-mono"
                value={devDays}
                onChange={(e) => setDevDays(Number(e.target.value) || 90)}
                aria-label={text('有效天数', 'Valid days')}
              />
              <button type="submit" className="cp-auth-secondary-btn" disabled={devBusy}>
                {devBusy ? text('签发中…', 'Issuing…') : text('+ 签发令牌', '+ Issue token')}
              </button>
            </div>
          </form>

          {newlyMintedToken && (
            <div className="cp-ob-prefill-banner" role="status" style={{ marginTop: 12 }}>
              <div>
                <strong>{text('新令牌已生成（仅明文展示一次，请妥善复制）：', 'New token issued (shown once): ')}</strong>
                <code style={{ marginLeft: 8, userSelect: 'all' }}>{newlyMintedToken}</code>
              </div>
            </div>
          )}

          {devTokens.length > 0 && (
            <div style={{ marginTop: 14, display: 'flex', flexDirection: 'column', gap: 8 }}>
              {devTokens.map((tok) => (
                <div
                  key={tok.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 12,
                    padding: '10px 12px',
                    borderRadius: 10,
                    border: '1px solid var(--cp-border-default)',
                    fontSize: 12.5,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <code style={{ fontWeight: 700 }}>{tok.token_prefix}…</code>
                    <span>{tok.bound_username ? `@${tok.bound_username}` : text('未绑定', 'Unbound')}</span>
                    {tok.note && <span style={{ opacity: 0.75 }}>· {tok.note}</span>}
                    <span className="ia-inspector-chip">{tok.status}</span>
                  </div>
                  {tok.status === 'ACTIVE' && (
                    <button
                      type="button"
                      className="cp-auth-secondary-btn"
                      onClick={async () => {
                        await authApi.revokeDeveloperToken(tok.id);
                        const refreshed = await authApi.listDeveloperTokens();
                        setDevTokens(refreshed.items);
                      }}
                    >
                      {text('吊销', 'Revoke')}
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      <WeChatQrModal
        open={wechatLinkOpen}
        intent="link"
        redirectTo="/settings"
        onClose={() => setWechatLinkOpen(false)}
      />
    </div>
  );
}

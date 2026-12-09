import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, normalizeError } from "../../api/client";
import { useLocale } from "../../i18n";
import { Icon } from "../kit/Icon";
import { TactileButton } from "../kit/TactileControls";
import type { ClientEffect, ConfigCardPayload, GithubRepoItem } from "./model";

const LLM_PRESET_DEFAULTS: Record<string, { label: string; baseUrl: string; model: string }> = {
  deepseek: { label: "DeepSeek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  gemini: { label: "Google Gemini", baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai", model: "gemini-2.5-flash" },
  openai: { label: "OpenAI", baseUrl: "https://api.openai.com/v1", model: "gpt-4.1-mini" },
  anthropic: { label: "Anthropic", baseUrl: "https://api.anthropic.com/v1", model: "claude-sonnet-4-20250514" },
  siliconflow: { label: "SiliconFlow", baseUrl: "https://api.siliconflow.cn/v1", model: "deepseek-ai/DeepSeek-V3" },
  openrouter: { label: "OpenRouter", baseUrl: "https://openrouter.ai/api/v1", model: "google/gemini-2.5-flash" },
  custom: { label: "Custom OpenAI-Compatible", baseUrl: "", model: "" },
};

const ASR_PRESET_DEFAULTS: Record<string, { label: string; baseUrl: string; model: string }> = {
  siliconflow: { label: "SiliconFlow ASR", baseUrl: "https://api.siliconflow.cn/v1", model: "FunAudioLLM/SenseVoiceSmall" },
  openai: { label: "OpenAI Whisper", baseUrl: "https://api.openai.com/v1", model: "whisper-1" },
  groq: { label: "Groq Whisper", baseUrl: "https://api.groq.com/openai/v1", model: "whisper-large-v3-turbo" },
  custom: { label: "Custom ASR", baseUrl: "", model: "" },
};

interface ConfigCardProps {
  card: ConfigCardPayload;
  disabled?: boolean;
  onClientEffects?: (effects: ClientEffect[]) => void;
  onMutated?: () => void;
}

export function ConfigCard({ card, disabled = false, onClientEffects, onMutated }: ConfigCardProps) {
  const en = useLocale() === "en";
  const copy = (zh: string, enText: string) => (en ? enText : zh);

  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [undone, setUndone] = useState(false);

  // Secret form state (never persisted to chat messages)
  const isAsr = card.secret_target === "asr_provider";
  const presets = isAsr ? ASR_PRESET_DEFAULTS : LLM_PRESET_DEFAULTS;
  const initialPreset = card.preset && presets[card.preset] ? card.preset : isAsr ? "siliconflow" : "deepseek";
  const [preset, setPreset] = useState(initialPreset);
  const [baseUrl, setBaseUrl] = useState(card.base_url || presets[initialPreset]?.baseUrl || "");
  const [modelName, setModelName] = useState(card.model || presets[initialPreset]?.model || "");
  const [secretValue, setSecretValue] = useState("");
  const [showSecret, setShowSecret] = useState(false);

  // GitHub connect state
  const [ghTab, setGhTab] = useState<"oauth" | "pat">(card.connected || card.can_use_oauth ? "oauth" : "pat");
  const [repos, setRepos] = useState<GithubRepoItem[]>(card.repos ?? []);
  const [ghConnected, setGhConnected] = useState<boolean>(Boolean(card.connected));
  const [repoFilter, setRepoFilter] = useState("");
  const [importingRepo, setImportingRepo] = useState<string | null>(null);
  const [importedRepos, setImportedRepos] = useState<Record<string, boolean>>({});

  // Upload handoff state
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  function handlePresetChange(next: string) {
    setPreset(next);
    const meta = presets[next];
    if (meta) {
      if (meta.baseUrl) setBaseUrl(meta.baseUrl);
      if (meta.model) setModelName(meta.model);
    }
  }

  async function handleSecretSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (busy || disabled || !secretValue.trim()) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const target = card.secret_target;
      if (target === "github_pat") {
        await api.put("/settings/workspace-github", { token: secretValue.trim() });
        setSecretValue("");
        setStatusMsg(copy("GitHub 令牌已加密保存，现在可直接导入私有仓库。", "GitHub token encrypted & saved."));
        setGhConnected(true);
        try {
          const listRes = await api.get<{ repos?: GithubRepoItem[] }>("/projects/github-repos");
          if (Array.isArray(listRes?.repos)) setRepos(listRes.repos);
          setGhTab("oauth");
        } catch {
          /* optional immediate repo list */
        }
      } else if (target === "gitcode_pat") {
        await api.put("/settings/gitcode", { token: secretValue.trim() });
        setSecretValue("");
        setStatusMsg(copy("GitCode 令牌已加密保存。", "GitCode token encrypted & saved."));
      } else if (target === "asr_provider") {
        await api.put("/settings/asr", {
          provider: preset,
          base_url: baseUrl.trim(),
          model: modelName.trim(),
          api_key: secretValue.trim(),
        });
        setSecretValue("");
        setStatusMsg(copy("Cloud ASR 密钥已加密保存。", "Cloud ASR key encrypted & saved."));
      } else {
        const cleanModel = modelName.trim() || presets[preset]?.model || "gpt-4.1-mini";
        const entryId = `${preset}::${cleanModel}`;
        await api.put(`/settings/models/providers/${encodeURIComponent(preset)}`, {
          provider: preset,
          name: presets[preset]?.label || preset,
          base_url: baseUrl.trim() || presets[preset]?.baseUrl || "",
          api_key: secretValue.trim(),
          models: [{ id: entryId, model: cleanModel, label: cleanModel, enabled: true }],
        });
        setSecretValue("");
        setStatusMsg(copy(`已加密保存 ${preset} (${cleanModel}) 并同步模型选择器。`, `Saved ${preset} (${cleanModel}) securely.`));
      }
      window.dispatchEvent(new Event("interview-context-changed"));
      onMutated?.();
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("保存失败，请检查密钥与地址。", "Save failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleImportGithubRepo(repo: GithubRepoItem) {
    if (importingRepo || disabled) return;
    setImportingRepo(repo.full_name);
    setErrorMsg(null);
    try {
      await api.post("/projects/scan-url", {
        url: repo.html_url,
        name: repo.name,
        acknowledge_source_transfer: false,
      });
      setImportedRepos((prev) => ({ ...prev, [repo.full_name]: true }));
      setStatusMsg(copy(`已导入项目「${repo.full_name}」到项目档案库。`, `Imported ${repo.full_name} into workspace.`));
      window.dispatchEvent(new Event("interview-context-changed"));
      onMutated?.();
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("导入仓库失败。", "Repo import failed."));
    } finally {
      setImportingRepo(null);
    }
  }

  async function handleRefreshGithubRepos() {
    if (busy || disabled) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.get<{ connected?: boolean; repos?: GithubRepoItem[]; error?: string | null }>(
        `/projects/github-repos${repoFilter.trim() ? `?q=${encodeURIComponent(repoFilter.trim())}` : ""}`,
      );
      setGhConnected(Boolean(res?.connected));
      setRepos(Array.isArray(res?.repos) ? res.repos : []);
      if (res?.error) setErrorMsg(res.error);
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("拉取仓库列表失败。", "Failed to load repositories."));
    } finally {
      setBusy(false);
    }
  }

  async function handleUploadFiles(files: FileList | null) {
    if (!files || files.length === 0 || busy || disabled) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const target = card.upload_target || "knowledge_document";
      if (target === "ephemeral_project_upload") {
        const form = new FormData();
        form.append("file", files[0]);
        await api.upload("/projects/scan-ephemeral-upload", form);
        setStatusMsg(copy(`已阅后即焚解析「${files[0].name}」并同步项目档案。`, `Parsed ${files[0].name} into project dossier.`));
      } else if (target === "interview_notes") {
        const form = new FormData();
        for (const f of Array.from(files)) form.append("files", f);
        await api.upload("/tasks/import-interview-notes", form);
        setStatusMsg(copy(`已提交 ${files.length} 个面经文件进入后台策展队列。`, `Queued ${files.length} interview note file(s).`));
      } else {
        const form = new FormData();
        for (const f of Array.from(files)) form.append("files", f);
        await api.upload("/knowledge/documents", form);
        setStatusMsg(copy(`已上传 ${files.length} 份文档至知识库并开始建索引。`, `Uploaded ${files.length} doc(s) to Knowledge Base.`));
      }
      window.dispatchEvent(new Event("interview-context-changed"));
      onMutated?.();
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("文件上传失败。", "Upload failed."));
    } finally {
      setBusy(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function handleUndo() {
    if (!card.audit_id || busy || undone || disabled) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.post<{ client_effects?: ClientEffect[] }>(`/config-actions/audit/${card.audit_id}/undo`, {});
      setUndone(true);
      setStatusMsg(copy("已撤销本次配置修改。", "Configuration change reverted."));
      if (res?.client_effects?.length) {
        onClientEffects?.(res.client_effects);
      } else {
        window.dispatchEvent(new Event("interview-context-changed"));
      }
      onMutated?.();
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("撤销失败。", "Undo failed."));
    } finally {
      setBusy(false);
    }
  }

  const filteredRepos = repos.filter((r) => {
    const q = repoFilter.trim().toLowerCase();
    if (!q) return true;
    return (
      r.full_name.toLowerCase().includes(q) ||
      (r.description || "").toLowerCase().includes(q) ||
      (r.language || "").toLowerCase().includes(q)
    );
  });

  return (
    <section className={`cp-cfg-card cp-cfg-card--${card.kind}`} data-config-card-kind={card.kind}>
      <header className="cp-cfg-card__head">
        <div className="cp-cfg-card__title-wrap">
          <span className="cp-cfg-card__badge">
            {card.kind === "secret_form"
              ? copy("加密安全卡片", "ENCRYPTED")
              : card.kind === "github_connect"
                ? "GITHUB"
                : card.kind === "upload_handoff"
                  ? copy("文件直传", "UPLOAD")
                  : card.kind === "audit_receipt"
                    ? copy("T1 · 已生效", "T1 · APPLIED")
                    : card.kind === "guarded_link"
                      ? copy("安全门禁", "GUARDED")
                      : copy("T0 · 实时配置", "T0 · STATUS")}
          </span>
          <h4 className="cp-cfg-card__title">{card.title}</h4>
        </div>
        {card.link_to ? (
          <Link to={card.link_to} className="cp-cfg-card__link">
            {card.link_label || copy("前往设置", "Open")} →
          </Link>
        ) : null}
      </header>

      {card.summary ? <p className="cp-cfg-card__summary">{card.summary}</p> : null}

      {(card.items?.length || card.details?.length) ? (
        <dl className="cp-cfg-card__dl">
          {(card.items || card.details || []).map((it, i) => (
            <div key={`${it.label}-${i}`} className="cp-cfg-card__row">
              <dt>{it.label}</dt>
              <dd>{it.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}

      {card.kind === "secret_form" ? (
        <form className="cp-cfg-card__form" onSubmit={(e) => void handleSecretSubmit(e)}>
          {(card.secret_target === "llm_provider" || card.secret_target === "asr_provider") ? (
            <div className="cp-cfg-card__grid">
              <label>
                <span>{copy("服务商", "Provider")}</span>
                <select value={preset} onChange={(e) => handlePresetChange(e.target.value)} disabled={busy || disabled}>
                  {Object.entries(presets).map(([id, meta]) => (
                    <option key={id} value={id}>{meta.label}</option>
                  ))}
                </select>
              </label>
              <label>
                <span>{copy("模型 ID", "Model")}</span>
                <input type="text" value={modelName} onChange={(e) => setModelName(e.target.value)} disabled={busy || disabled} placeholder="deepseek-chat" />
              </label>
              <label className="cp-cfg-card__full">
                <span>Base URL</span>
                <input type="url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} disabled={busy || disabled} placeholder="https://api.deepseek.com/v1" />
              </label>
            </div>
          ) : null}
          <label className="cp-cfg-card__secret-field">
            <span>{copy("密钥 / Token（不入聊天记录）", "Secret / Token (never stored in chat)")}</span>
            <div className="cp-cfg-card__secret-row">
              <input
                type={showSecret ? "text" : "password"}
                value={secretValue}
                onChange={(e) => setSecretValue(e.target.value)}
                disabled={busy || disabled}
                autoComplete="new-password"
                placeholder={card.secret_target === "github_pat" ? "ghp_... / github_pat_..." : "sk-..."}
              />
              <button type="button" className="cp-cfg-card__ghost" onClick={() => setShowSecret((v) => !v)}>
                {showSecret ? copy("隐藏", "Hide") : copy("显示", "Show")}
              </button>
            </div>
          </label>
          <div className="cp-cfg-card__actions">
            <TactileButton type="submit" variant="primary" size="sm" disabled={busy || disabled || !secretValue.trim()}>
              {busy ? copy("加密保存中…", "Saving…") : copy("加密保存并生效", "Encrypt & Save")}
            </TactileButton>
          </div>
        </form>
      ) : null}

      {card.kind === "github_connect" ? (
        <div className="cp-cfg-card__github">
          <div className="cp-cfg-card__tabs">
            <button type="button" className={ghTab === "oauth" ? "is-active" : ""} onClick={() => setGhTab("oauth")}>
              {ghConnected ? copy("我的仓库列表", "My Repositories") : copy("OAuth 一键授权", "GitHub OAuth")}
            </button>
            <button type="button" className={ghTab === "pat" ? "is-active" : ""} onClick={() => setGhTab("pat")}>
              {copy("使用 PAT 令牌", "Personal Access Token")}
            </button>
          </div>

          {ghTab === "oauth" ? (
            <div className="cp-cfg-card__gh-body">
              <div className="cp-cfg-card__actions">
                {card.can_use_oauth && card.oauth_start_url ? (
                  <TactileButton
                    variant="primary"
                    size="sm"
                    disabled={disabled}
                    onClick={() => window.location.assign(card.oauth_start_url!)}
                  >
                    {ghConnected ? copy("重新授权 GitHub", "Reconnect GitHub") : copy("一键连接 GitHub（支持私有仓）", "Connect GitHub (OAuth)")}
                  </TactileButton>
                ) : null}
                {ghConnected ? (
                  <TactileButton variant="secondary" size="sm" disabled={busy || disabled} onClick={() => void handleRefreshGithubRepos()}>
                    {busy ? copy("加载中…", "Loading…") : copy("刷新仓库列表", "Refresh Repos")}
                  </TactileButton>
                ) : null}
              </div>

              {ghConnected ? (
                <>
                  <input
                    className="cp-cfg-card__search"
                    type="search"
                    value={repoFilter}
                    onChange={(e) => setRepoFilter(e.target.value)}
                    placeholder={copy("筛选仓库名、语言或简介…", "Filter repositories…")}
                  />
                  <ul className="cp-cfg-card__repo-list">
                    {filteredRepos.slice(0, 12).map((repo) => (
                      <li key={repo.full_name} className="cp-cfg-card__repo-item">
                        <div>
                          <strong>{repo.full_name}</strong>
                          {repo.private ? <span className="cp-cfg-card__tag">Private</span> : null}
                          {repo.language ? <span className="cp-cfg-card__tag">{repo.language}</span> : null}
                          {repo.description ? <p>{repo.description}</p> : null}
                        </div>
                        <TactileButton
                          variant={importedRepos[repo.full_name] ? "secondary" : "primary"}
                          size="sm"
                          disabled={disabled || importingRepo === repo.full_name || Boolean(importedRepos[repo.full_name])}
                          onClick={() => void handleImportGithubRepo(repo)}
                        >
                          {importedRepos[repo.full_name]
                            ? copy("已导入", "Imported")
                            : importingRepo === repo.full_name
                              ? copy("导入中…", "Importing…")
                              : copy("一键导入", "Import")}
                        </TactileButton>
                      </li>
                    ))}
                    {filteredRepos.length === 0 ? (
                      <li className="cp-cfg-card__empty">{copy("暂无匹配仓库，可点击上方刷新。", "No matching repositories.")}</li>
                    ) : null}
                  </ul>
                </>
              ) : (
                <p className="cp-cfg-card__hint">
                  {card.can_use_oauth
                    ? copy("授权后自动返回本对话并展示你的公开与私有仓库。", "Returns directly to this chat with your repositories ready to import.")
                    : copy("当前环境未启用 GitHub OAuth，请切换到「使用 PAT 令牌」标签页加密保存。", "GitHub OAuth is not configured on this server; switch to the PAT tab to connect securely.")}
                </p>
              )}
            </div>
          ) : (
            <form
              className="cp-cfg-card__form"
              onSubmit={(e) => {
                e.preventDefault();
                void handleSecretSubmit({ ...e, preventDefault() {} } as React.FormEvent);
              }}
            >
              <label className="cp-cfg-card__secret-field">
                <span>GitHub Personal Access Token (repo / read-only)</span>
                <div className="cp-cfg-card__secret-row">
                  <input
                    type={showSecret ? "text" : "password"}
                    value={secretValue}
                    onChange={(e) => setSecretValue(e.target.value)}
                    disabled={busy || disabled}
                    autoComplete="new-password"
                    placeholder="ghp_... / github_pat_..."
                  />
                  <button type="button" className="cp-cfg-card__ghost" onClick={() => setShowSecret((v) => !v)}>
                    {showSecret ? copy("隐藏", "Hide") : copy("显示", "Show")}
                  </button>
                </div>
              </label>
              <div className="cp-cfg-card__actions">
                <TactileButton
                  type="button"
                  variant="primary"
                  size="sm"
                  disabled={busy || disabled || !secretValue.trim()}
                  onClick={async () => {
                    if (busy || disabled || !secretValue.trim()) return;
                    setBusy(true);
                    setErrorMsg(null);
                    try {
                      await api.put("/settings/workspace-github", { token: secretValue.trim() });
                      setSecretValue("");
                      setGhConnected(true);
                      setStatusMsg(copy("GitHub PAT 已加密保存，正在加载仓库列表…", "PAT saved securely. Loading repos…"));
                      const res = await api.get<{ repos?: GithubRepoItem[] }>("/projects/github-repos");
                      if (Array.isArray(res?.repos)) setRepos(res.repos);
                      setGhTab("oauth");
                      window.dispatchEvent(new Event("interview-context-changed"));
                      onMutated?.();
                    } catch (err) {
                      setErrorMsg(normalizeError(err).message || copy("保存 PAT 失败。", "Failed to save PAT."));
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {busy ? copy("保存中…", "Saving…") : copy("加密保存并拉取仓库", "Save PAT & Load Repos")}
                </TactileButton>
              </div>
            </form>
          )}
        </div>
      ) : null}

      {card.kind === "upload_handoff" ? (
        <div className="cp-cfg-card__actions">
          <input
            ref={fileInputRef}
            type="file"
            hidden
            multiple={card.upload_target !== "ephemeral_project_upload"}
            accept={card.accept || ".pdf,.docx,.md,.txt,.zip"}
            onChange={(e) => void handleUploadFiles(e.target.files)}
          />
          <TactileButton
            variant="primary"
            size="sm"
            disabled={busy || disabled}
            onClick={() => fileInputRef.current?.click()}
          >
            {busy ? copy("上传处理中…", "Uploading…") : copy("选择文件并立即导入", "Choose File(s) & Import")}
          </TactileButton>
        </div>
      ) : null}

      {card.kind === "audit_receipt" && card.undo_supported && card.audit_id ? (
        <footer className="cp-cfg-card__foot">
          <TactileButton
            variant="secondary"
            size="sm"
            disabled={busy || undone || disabled}
            onClick={() => void handleUndo()}
          >
            {undone ? copy("已撤销", "Reverted") : busy ? copy("撤销中…", "Reverting…") : copy("一键撤销", "Undo")}
          </TactileButton>
        </footer>
      ) : null}

      {card.kind === "guarded_link" && card.link_to ? (
        <footer className="cp-cfg-card__foot">
          <Link to={card.link_to} className="cp-cfg-card__cta">
            <Icon name="settings" size={14} />
            <span>{card.link_label || copy("打开安全设置页", "Open Settings")}</span>
          </Link>
        </footer>
      ) : null}

      {statusMsg ? <p className="cp-cfg-card__status" role="status">{statusMsg}</p> : null}
      {errorMsg ? <p className="cp-cfg-card__error" role="alert">{errorMsg}</p> : null}
    </section>
  );
}

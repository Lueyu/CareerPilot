import { useState } from "react";
import { Link } from "react-router-dom";
import { api, normalizeError } from "../../api/client";
import { useLocale } from "../../i18n";
import type { ClientEffect } from "./model";

export type IngestProgressStage =
  | "analyzing_url"
  | "queued_offline"
  | "awaiting_user_auth"
  | "shallow_ready"
  | "cloning"
  | "building_card"
  | "done"
  | "failed"
  | "login_wall"
  | string;

export interface IngestRepoChoice {
  full_name: string;
  url?: string;
  html_url?: string;
  language?: string;
  description?: string;
  stars?: number;
}

export interface IngestProgressCardPayload {
  card_kind?: "ingest_progress" | string;
  stage?: IngestProgressStage;
  title?: string;
  summary?: string;
  message?: string;
  url?: string;
  link_type?: string;
  provider?: string;
  platform_label?: string;
  execution_location?: string;
  target_resource_kind?: string;
  task_id?: string | number | null;
  project_id?: number | null;
  resource_kind?: string | null;
  resource_id?: number | string | null;
  queued_offline?: boolean;
  device_required?: boolean;
  ui_navigate?: string | null;
  verification_uri?: string | null;
  user_code?: string | null;
  repo_choices?: IngestRepoChoice[];
  focus_path?: string | null;
  focus_ref?: string | null;
  guidance_zh?: string | null;
  fallback_actions?: string[];
  error?: string | null;
}

export interface IngestProgressCardProps {
  card: IngestProgressCardPayload;
  disabled?: boolean;
  onSelectRepos?: (urls: string[]) => void | Promise<void>;
  onPollTask?: (taskId: string) => void | Promise<void>;
  onUploadScreenshots?: (files: FileList) => void | Promise<void>;
  onClientEffects?: (effects: ClientEffect[]) => void;
  onMutated?: () => void;
}

function safeExternalHttpUrl(raw: string | null | undefined): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : null;
}

function isSafeInternalRoute(route: string | null | undefined): route is string {
  return typeof route === "string" && route.startsWith("/") && !route.startsWith("//");
}

function stageBadge(stage: string, english: boolean): string {
  const map: Record<string, [string, string]> = {
    analyzing_url: ["识别链接", "ANALYZING"],
    queued_offline: ["离线排队", "QUEUED"],
    awaiting_user_auth: ["等待授权", "DEVICE AUTH"],
    shallow_ready: ["浅卡就绪", "SHALLOW"],
    cloning: ["拉取源码", "CLONING"],
    building_card: ["构建深度卡", "BUILDING"],
    done: ["导入完成", "DONE"],
    failed: ["导入失败", "FAILED"],
    login_wall: ["需客户端抓取", "CAPTURE"],
  };
  const pair = map[stage] || ["链接导入", "INGEST"];
  return english ? pair[1] : pair[0];
}

export function IngestProgressCard({
  card,
  disabled = false,
  onSelectRepos,
  onPollTask,
  onUploadScreenshots,
  onClientEffects,
  onMutated,
}: IngestProgressCardProps) {
  const english = useLocale() === "en";
  const copy = (zh: string, en: string) => (english ? en : zh);
  const stage = String(card.stage || "analyzing_url");
  const title = card.title || copy("链接一键导入", "One-Paste Link Ingest");
  const summary = card.summary || card.message || "";
  const userCode = (card.user_code || "").trim();
  const safeAuthUri = safeExternalHttpUrl(card.verification_uri);
  const repoChoices = Array.isArray(card.repo_choices) ? card.repo_choices.slice(0, 3) : [];
  const navRoute = isSafeInternalRoute(card.ui_navigate)
    ? card.ui_navigate
    : card.queued_offline || card.device_required
      ? "/settings/devices"
      : null;

  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(card.error || null);

  async function handleCopyCode() {
    if (!userCode) return;
    try {
      await globalThis.navigator?.clipboard?.writeText(userCode);
      setCopied(true);
      setStatusMsg(copy("已复制授权码。", "Code copied."));
    } catch {
      setErrorMsg(copy("复制失败，请手动选中授权码复制。", "Copy failed."));
    }
  }

  async function handlePickRepos(urls: string[]) {
    const clean = urls.map((u) => u.trim()).filter(Boolean);
    if (clean.length === 0 || busy || disabled) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      if (onSelectRepos) {
        await onSelectRepos(clean);
      } else {
        for (const url of clean) {
          await api.post("/projects/scan-url", { url });
        }
        onClientEffects?.([{ type: "refresh_context" }]);
        onMutated?.();
      }
      setStatusMsg(copy(`已提交 ${clean.length} 个仓库导入。`, `Queued ${clean.length} repo(s).`));
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("仓库导入失败。", "Import failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handlePoll() {
    if (!card.task_id || busy || disabled) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      if (onPollTask) {
        await onPollTask(String(card.task_id));
      } else {
        await api.get(`/devices/tasks/${encodeURIComponent(String(card.task_id))}`);
      }
      onMutated?.();
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("刷新任务状态失败。", "Failed to poll task."));
    } finally {
      setBusy(false);
    }
  }

  async function handleScreenshotFiles(files: FileList | null) {
    if (!files || files.length === 0 || busy || disabled) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      if (onUploadScreenshots) {
        await onUploadScreenshots(files);
        setStatusMsg(copy(`已提交 ${files.length} 张截图等待提取。`, `Submitted ${files.length} screenshot(s).`));
      } else {
        setStatusMsg(copy(`已选择 ${files.length} 张截图，请确认后提取。`, `Selected ${files.length} image(s).`));
      }
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("截图上传失败。", "Screenshot upload failed."));
    } finally {
      setBusy(false);
    }
  }

  const allRepoUrls = repoChoices
    .map((r) => r.html_url || r.url || (r.full_name ? `https://github.com/${r.full_name}` : ""))
    .filter(Boolean);

  return (
    <section
      className={`cp-cfg-card cp-ingest-card cp-ingest-card--${stage}`}
      data-policy-card-kind="ingest_progress"
      data-ingest-stage={stage}
      role={stage === "failed" ? "alert" : "region"}
      aria-label={title}
    >
      <header className="cp-cfg-card__head">
        <div className="cp-cfg-card__title-wrap">
          <span className="cp-cfg-card__badge cp-ingest-card__badge">{stageBadge(stage, english)}</span>
          {card.platform_label ? <span className="cp-cfg-card__tag">{card.platform_label}</span> : null}
          <h4 className="cp-cfg-card__title">{title}</h4>
        </div>
        {navRoute ? (
          <Link to={navRoute} className="cp-cfg-card__link">
            {copy("管理本地设备", "Manage Devices")}
          </Link>
        ) : null}
      </header>

      {card.url ? <p className="cp-ingest-card__url">{card.url}</p> : null}
      {summary ? <p className="cp-cfg-card__summary">{summary}</p> : null}

      {card.focus_path || card.focus_ref ? (
        <div className="cp-ingest-card__focus">
          {card.focus_path ? <span>{copy(`聚焦路径：${card.focus_path}`, `Focus path: ${card.focus_path}`)}</span> : null}
          {card.focus_ref ? <span>{copy(`聚焦改动：${card.focus_ref}`, `Focus ref: ${card.focus_ref}`)}</span> : null}
        </div>
      ) : null}

      {stage === "awaiting_user_auth" && userCode ? (
        <div className="cp-ingest-card__auth-box">
          <div className="cp-ingest-card__code-row">
            <code className="cp-ingest-card__code" aria-label={copy("设备授权码", "Device user code")}>
              {userCode}
            </code>
            <button
              type="button"
              className="cp-cfg-card__ghost"
              disabled={disabled || busy}
              onClick={() => void handleCopyCode()}
            >
              {copied ? copy("已复制", "Copied") : copy("复制授权码", "Copy Code")}
            </button>
          </div>
          <div className="cp-cfg-card__actions">
            {safeAuthUri ? (
              <a
                href={safeAuthUri}
                target="_blank"
                rel="noopener noreferrer"
                className="cp-ingest-card__auth-link"
              >
                {copy("打开授权页", "Open Authorization Page")}
              </a>
            ) : null}
            {card.task_id ? (
              <button
                type="button"
                className="cp-cfg-card__ghost"
                disabled={disabled || busy}
                onClick={() => void handlePoll()}
              >
                {copy("我已完成授权，刷新进度", "Refresh Status")}
              </button>
            ) : null}
          </div>
        </div>
      ) : null}

      {repoChoices.length > 0 ? (
        <div className="cp-ingest-card__repos">
          <ul className="cp-cfg-card__repo-list">
            {repoChoices.map((repo) => {
              const targetUrl = repo.html_url || repo.url || `https://github.com/${repo.full_name}`;
              return (
                <li key={repo.full_name} className="cp-cfg-card__repo-item">
                  <div className="cp-ingest-card__repo-meta">
                    <strong>{repo.full_name}</strong>
                    {repo.language ? <span className="cp-cfg-card__tag">{repo.language}</span> : null}
                    {typeof repo.stars === "number" ? <span className="cp-cfg-card__tag">★ {repo.stars}</span> : null}
                    {repo.description ? <p>{repo.description}</p> : null}
                  </div>
                  <button
                    type="button"
                    className="cp-cfg-card__ghost"
                    disabled={disabled || busy}
                    onClick={() => void handlePickRepos([targetUrl])}
                  >
                    {copy(`导入 ${repo.full_name}`, `Import ${repo.full_name}`)}
                  </button>
                </li>
              );
            })}
          </ul>
          {allRepoUrls.length > 1 ? (
            <div className="cp-cfg-card__actions">
              <button
                type="button"
                className="cp-hitl-btn cp-hitl-btn--approve"
                disabled={disabled || busy}
                onClick={() => void handlePickRepos(allRepoUrls)}
              >
                {copy(`一键导入全部 Top ${allRepoUrls.length}`, `Import All Top ${allRepoUrls.length}`)}
              </button>
            </div>
          ) : null}
        </div>
      ) : null}

      {stage === "queued_offline" ? (
        <p className="cp-ingest-card__hint">
          {copy(
            "本地设备当前离线，source.import_url 任务已安全排队；设备上线后自动拉取。",
            "Local device is offline. Task is queued and will run automatically once online.",
          )}
        </p>
      ) : null}

      {stage === "login_wall" ? (
        <div className="cp-ingest-card__login-wall">
          <p className="cp-ingest-card__hint">
            {card.guidance_zh ||
              copy(
                "该页面受登录态保护，不要求第三方密码。请使用浏览器插件在已登录页一键抓取，或上传手机截图提取。",
                "Login-protected page. Use the browser extension on your logged-in tab or upload screenshots.",
              )}
          </p>
          <div className="cp-ingest-card__wall-actions">
            <span className="cp-cfg-card__tag">{copy("推荐：浏览器插件一键抓取", "Browser Extension Capture")}</span>
            <label className="cp-ingest-card__upload-label">
              <span>{copy("手机截图多图提取", "Upload Screenshots")}</span>
              <input
                type="file"
                accept="image/*"
                multiple
                disabled={disabled || busy}
                onChange={(e) => void handleScreenshotFiles(e.target.files)}
              />
            </label>
          </div>
        </div>
      ) : null}

      {statusMsg ? <p className="cp-cfg-card__status">{statusMsg}</p> : null}
      {errorMsg ? (
        <p className="cp-cfg-card__error" role="alert">
          {errorMsg}
        </p>
      ) : null}
    </section>
  );
}

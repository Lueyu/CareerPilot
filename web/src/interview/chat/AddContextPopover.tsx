import { useEffect, useMemo, useState, type FormEvent, type RefObject } from "react";
import { Link } from "react-router-dom";
import {
  BookOpen,
  Briefcase,
  Check,
  ClipboardCheck,
  FileArchive,
  FolderGit2,
  Image as ImageIcon,
  Link2,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "../../api/client";
import { useLocale } from "../../i18n";
import type { ContextAttachment, ModelOption } from "./model";

type AssetTab = "question" | "project" | "exam" | "jd" | "note";

interface AssetItem {
  id: string;
  refId: string | number;
  kind: AssetTab;
  label: string;
  subtitle?: string;
  preview?: string;
}

export interface AddContextPopoverProps {
  open: boolean;
  query?: string;
  selectedModel: ModelOption | null;
  attachedIds?: ReadonlySet<string>;
  onPickDocFiles: () => void;
  onPickImageFiles: () => void;
  onAddContext: (item: ContextAttachment) => void;
  onClose: () => void;
  disabled?: boolean;
  popoverRef?: RefObject<HTMLElement>;
}

function normalizeUrlInput(raw: string): { url: string; label: string } | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const candidate = /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const parsed = new URL(candidate);
    if (!/^https?:$/i.test(parsed.protocol) || !parsed.hostname.includes(".")) return null;
    const cleanPath = parsed.pathname && parsed.pathname !== "/" ? parsed.pathname.slice(0, 32) : "";
    return {
      url: parsed.toString(),
      label: `${parsed.hostname}${cleanPath}`,
    };
  } catch {
    return null;
  }
}

export function AddContextPopover({
  open,
  query = "",
  selectedModel,
  attachedIds,
  onPickDocFiles,
  onPickImageFiles,
  onAddContext,
  onClose,
  disabled = false,
  popoverRef,
}: AddContextPopoverProps) {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);

  const [urlDraft, setUrlDraft] = useState("");
  const [urlError, setUrlError] = useState("");
  const [activeTab, setActiveTab] = useState<AssetTab>("question");
  const [search, setSearch] = useState(query);
  const [loadingTab, setLoadingTab] = useState<AssetTab | null>(null);
  const [assetsByTab, setAssetsByTab] = useState<Partial<Record<AssetTab, AssetItem[]>>>({});

  useEffect(() => {
    setSearch(query);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    if (assetsByTab[activeTab] !== undefined) return;
    let active = true;
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    setLoadingTab(activeTab);

    const load = async (): Promise<AssetItem[]> => {
      if (activeTab === "question") {
        const res = await api.get<{
          items?: Array<{ id: number; short_code?: string; title?: string; topic?: string; skill_name?: string }>;
        }>("/bank?limit=20", ctrl?.signal);
        return (res?.items ?? []).map((q) => ({
          id: `question:${q.id}`,
          refId: q.id,
          kind: "question" as const,
          label: q.title || q.short_code || `#${q.id}`,
          subtitle: [q.short_code, q.topic || q.skill_name].filter(Boolean).join(" · "),
          preview: q.title || "",
        }));
      }
      if (activeTab === "project") {
        const res = await api.get<{
          items?: Array<{ id: number; name?: string; title?: string; repo_url?: string; stack?: string; summary?: string }>;
        }>("/projects", ctrl?.signal);
        return (res?.items ?? []).map((p) => ({
          id: `project:${p.id}`,
          refId: p.id,
          kind: "project" as const,
          label: p.name || p.title || `Project #${p.id}`,
          subtitle: p.stack || p.repo_url || "",
          preview: p.summary || p.name || p.title || "",
        }));
      }
      if (activeTab === "exam") {
        const res = await api.get<{
          history?: Array<{ id: number; title?: string; score?: number | null; status?: string; question_count?: number }>;
          items?: Array<{ id: number; title?: string; score?: number | null; status?: string }>;
        }>("/exams/history", ctrl?.signal);
        const list = res?.history ?? res?.items ?? [];
        return list.map((e) => ({
          id: `exam:${e.id}`,
          refId: e.id,
          kind: "exam" as const,
          label: e.title || `Exam #${e.id}`,
          subtitle:
            typeof e.score === "number"
              ? `${Math.round(e.score)} 分`
              : e.status || "",
          preview: `${e.title || `Exam #${e.id}`}${typeof e.score === "number" ? ` (${Math.round(e.score)}分)` : ""}`,
        }));
      }
      if (activeTab === "jd") {
        const res = await api.get<{
          standard?: { id?: number; role?: string; level?: string; note?: string } | null;
          rows?: Array<{ skill?: { name?: string }; target_level?: number; weight_pct?: number }>;
        }>("/benchmark", ctrl?.signal);
        if (!res?.standard) return [];
        const std = res.standard;
        const summary = (res.rows ?? [])
          .slice(0, 4)
          .map((r) => `${r.skill?.name ?? ""} L${r.target_level ?? ""}`)
          .filter(Boolean)
          .join(" · ");
        return [
          {
            id: `jd:${std.id ?? "active"}`,
            refId: std.id ?? "active",
            kind: "jd" as const,
            label: `${std.role || label("目标岗位 JD", "Target JD")}${std.level ? ` (${std.level})` : ""}`,
            subtitle: summary || std.note || "",
            preview: [std.role, std.level, summary, std.note].filter(Boolean).join(" | "),
          },
        ];
      }
      const res = await api.get<{
        items?: Array<{ id: number; title?: string; summary?: string; updated_at?: string }>;
      }>("/study/notes", ctrl?.signal);
      return (res?.items ?? []).map((n) => ({
        id: `note:${n.id}`,
        refId: n.id,
        kind: "note" as const,
        label: n.title || `Note #${n.id}`,
        subtitle: n.summary ? n.summary.slice(0, 60) : "",
        preview: n.summary || n.title || "",
      }));
    };

    void load()
      .then((items) => {
        if (!active) return;
        setAssetsByTab((prev) => ({ ...prev, [activeTab]: items }));
      })
      .catch(() => {
        if (!active) return;
        setAssetsByTab((prev) => ({ ...prev, [activeTab]: [] }));
      })
      .finally(() => {
        if (active) setLoadingTab((cur) => (cur === activeTab ? null : cur));
      });

    return () => {
      active = false;
      ctrl?.abort();
    };
  }, [open, activeTab, assetsByTab, english]);

  const filteredAssets = useMemo(() => {
    const list = assetsByTab[activeTab] ?? [];
    const q = search.trim().toLowerCase();
    if (!q) return list.slice(0, 12);
    return list
      .filter((item) => `${item.label} ${item.subtitle ?? ""}`.toLowerCase().includes(q))
      .slice(0, 12);
  }, [assetsByTab, activeTab, search]);

  if (!open) return null;

  const visionSupported = Boolean(selectedModel?.capabilities?.vision);
  const modelDisplayName =
    selectedModel?.label || selectedModel?.model || label("当前模型", "Current model");

  function handleUrlAttach(event?: FormEvent) {
    event?.preventDefault?.();
    const parsed = normalizeUrlInput(urlDraft);
    if (!parsed) {
      setUrlError(label("请输入有效的 http(s) 链接，例如 github.com/user/repo", "Enter a valid http(s) URL"));
      return;
    }
    setUrlError("");
    onAddContext({
      id: `url:${parsed.url}`,
      kind: "url",
      ref_id: parsed.url,
      label: parsed.label,
      subtitle: parsed.url,
      url: parsed.url,
      content_preview: parsed.url,
      pinned: false,
    });
    setUrlDraft("");
    onClose();
  }

  const assetTabs: ReadonlyArray<{ id: AssetTab; zh: string; en: string }> = [
    { id: "question", zh: "题库", en: "Questions" },
    { id: "project", zh: "项目", en: "Projects" },
    { id: "exam", zh: "考试", en: "Exams" },
    { id: "jd", zh: "目标 JD", en: "Target JD" },
    { id: "note", zh: "笔记", en: "Notes" },
  ];

  function renderAssetIcon(kind: AssetTab) {
    switch (kind) {
      case "question":
        return <Sparkles size={13} aria-hidden="true" />;
      case "project":
        return <FolderGit2 size={13} aria-hidden="true" />;
      case "exam":
        return <ClipboardCheck size={13} aria-hidden="true" />;
      case "jd":
        return <Briefcase size={13} aria-hidden="true" />;
      case "note":
        return <BookOpen size={13} aria-hidden="true" />;
    }
  }

  return (
    <section
      ref={popoverRef}
      className="ia-chat-palette ia-minimal-popover cp-add-context-popover"
      aria-label={label("添加上下文", "Add Context")}
      data-testid="composer-add-context-popover"
    >
      <header className="ia-chat-card-head cp-popover-head">
        <div className="cp-popover-title-group">
          <h3>{label("添加上下文 (Add Context)", "Add Context")}</h3>
        </div>
        <button
          type="button"
          className="cp-popover-close-btn"
          onClick={onClose}
          aria-label={label("关闭添加上下文", "Close Add Context")}
        >
          <X size={14} aria-hidden="true" />
        </button>
      </header>

      <div
        className={`cp-ctx-capability-bar ${visionSupported ? "is-multimodal" : "is-text-only"}`}
        data-testid="add-context-multimodal-bar"
        role="status"
      >
        <span className="cp-ctx-capability-copy">
          {visionSupported
            ? label(
                `🟢 当前模型 ${modelDisplayName} 支持多模态：可上传图片、PDF、DOCX 与 ZIP`,
                `🟢 Model ${modelDisplayName} supports multimodal: upload images, PDF, DOCX & ZIP`,
              )
            : label(
                `🟡 当前模型 ${modelDisplayName} 仅支持纯文本：PDF/DOCX/MD/ZIP 走本地文本解析；图片视觉理解不可用`,
                `🟡 Model ${modelDisplayName} is text-only: PDF/DOCX/MD/ZIP use local text parsing; image vision unavailable`,
              )}
        </span>
        {!visionSupported && (
          <Link
            to="/settings?tab=models"
            className="cp-ctx-settings-link"
            data-testid="add-context-models-link"
            onClick={onClose}
          >
            {label("切换模型 →", "Model settings →")}
          </Link>
        )}
      </div>

      <div className="cp-ctx-body">
        <div className="cp-ctx-section" data-testid="add-context-local-section">
          <div className="cp-ctx-section-head">
            <strong>{label("本地文件 / 图片 / 压缩包", "Local Files / Images / Archives")}</strong>
            <small>{label("本地临时解析，不强制入库", "Ephemeral local parsing")}</small>
          </div>
          <div className="cp-ctx-file-actions">
            <button
              type="button"
              className="cp-ctx-action-card"
              data-testid="add-context-doc-btn"
              disabled={disabled}
              onClick={() => {
                onClose();
                onPickDocFiles();
              }}
            >
              <FileArchive size={15} aria-hidden="true" />
              <span className="cp-ctx-action-copy">
                <strong>{label("选择文档 / 压缩包", "Upload Docs / ZIP")}</strong>
                <small>PDF · DOCX · MD · TXT · ZIP</small>
              </span>
            </button>
            <button
              type="button"
              className={`cp-ctx-action-card${!visionSupported ? " is-vision-disabled" : ""}`}
              data-testid="add-context-image-btn"
              disabled={disabled || !visionSupported}
              title={
                visionSupported
                  ? label("上传面经截图、架构图或白板照片", "Upload screenshots, diagrams, or whiteboard photos")
                  : label("当前模型仅支持纯文本，请切换支持视觉 👁️ 的多模态模型", "Current model is text-only; switch to a vision-capable model")
              }
              onClick={() => {
                if (!visionSupported) return;
                onClose();
                onPickImageFiles();
              }}
            >
              <ImageIcon size={15} aria-hidden="true" />
              <span className="cp-ctx-action-copy">
                <strong>{label("选择图片截图", "Upload Image")}</strong>
                <small>
                  {visionSupported
                    ? "PNG · JPG · WEBP"
                    : label("需多模态模型 👁️", "Requires vision 👁️")}
                </small>
              </span>
            </button>
          </div>
        </div>

        <div className="cp-ctx-section" data-testid="add-context-url-section">
          <div className="cp-ctx-section-head">
            <strong>{label("在线链接 (URL)", "Online Link (URL)")}</strong>
            <small>GitHub · GitLab · LinkedIn · JD</small>
          </div>
          <div className="cp-ctx-url-row">
            <span className="cp-ctx-url-icon" aria-hidden="true">
              <Link2 size={14} />
            </span>
            <input
              type="url"
              className="cp-ctx-url-input"
              data-testid="add-context-url-input"
              value={urlDraft}
              disabled={disabled}
              placeholder={label("粘贴 GitHub / JD / 技术文章链接…", "Paste GitHub / JD / article URL…")}
              onChange={(event) => {
                setUrlDraft(event.target.value);
                if (urlError) setUrlError("");
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  event.stopPropagation();
                  handleUrlAttach();
                }
              }}
            />
            <button
              type="button"
              className="cp-ctx-url-btn"
              data-testid="add-context-url-submit"
              disabled={disabled || !urlDraft.trim()}
              onClick={() => handleUrlAttach()}
            >
              {label("挂载", "Attach")}
            </button>
          </div>
          {urlError && (
            <p className="cp-ctx-inline-error" role="alert">
              {urlError}
            </p>
          )}
        </div>

        <div className="cp-ctx-section" data-testid="add-context-assets-section">
          <div className="cp-ctx-section-head">
            <strong>{label("站内资产 @检索", "Workspace Assets @Search")}</strong>
          </div>
          <div className="cp-ctx-asset-tabs" role="tablist" aria-label={label("站内资产分类", "Asset categories")}>
            {assetTabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={activeTab === tab.id}
                data-testid={`add-context-tab-${tab.id}`}
                className={`cp-ctx-asset-tab${activeTab === tab.id ? " is-active" : ""}`}
                onClick={() => setActiveTab(tab.id)}
              >
                {label(tab.zh, tab.en)}
              </button>
            ))}
          </div>
          <div className="cp-ctx-search-wrap">
            <Search size={13} aria-hidden="true" />
            <input
              type="search"
              className="cp-ctx-search-input"
              data-testid="add-context-asset-search"
              value={search}
              placeholder={label("按标题或关键词检索…", "Filter by title or keyword…")}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <div className="cp-ctx-asset-list">
            {loadingTab === activeTab ? (
              <p className="cp-ctx-empty">{label("正在加载站内资产…", "Loading workspace assets…")}</p>
            ) : filteredAssets.length === 0 ? (
              <p className="cp-ctx-empty">{label("当前分类暂无匹配项", "No matching items in this category")}</p>
            ) : (
              filteredAssets.map((item) => {
                const alreadyAttached = Boolean(attachedIds?.has(item.id));
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`cp-ctx-asset-row${alreadyAttached ? " is-attached" : ""}`}
                    data-testid={`add-context-asset-${item.id}`}
                    disabled={disabled}
                    onClick={() => {
                      onAddContext({
                        id: item.id,
                        kind: item.kind,
                        ref_id: item.refId,
                        label: item.label,
                        subtitle: item.subtitle,
                        content_preview: item.preview || item.label,
                        pinned: false,
                      });
                      onClose();
                    }}
                  >
                    <span className="cp-ctx-asset-icon">{renderAssetIcon(item.kind)}</span>
                    <span className="cp-ctx-asset-copy">
                      <strong>{item.label}</strong>
                      {item.subtitle && <small>{item.subtitle}</small>}
                    </span>
                    {alreadyAttached && <Check size={13} className="cp-ctx-asset-check" aria-hidden="true" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      </div>

      <footer className="cp-ctx-footer-hint" data-testid="add-context-footer-hint">
        {label(
          "默认随本条消息消费 · 点击芯片 📌 可固定为当前会话常驻",
          "Consumed with this message by default · Click 📌 on any chip to pin for this session",
        )}
      </footer>
    </section>
  );
}

export default AddContextPopover;

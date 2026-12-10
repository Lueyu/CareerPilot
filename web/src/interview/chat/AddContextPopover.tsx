import { useEffect, useState, type RefObject } from "react";
import { Link } from "react-router-dom";
import { FileArchive, FolderOpen, Image as ImageIcon, ShieldAlert, X } from "lucide-react";
import {
  authApi,
  fetchDomainPacksCatalog,
  resolveActivePack,
  type PackUiCapabilities,
} from "../../api/auth";
import { useLocale } from "../../i18n";
import type { ModelOption } from "./model";

export interface AddContextPopoverProps {
  open: boolean;
  selectedModel: ModelOption | null;
  hasAuthorizedFolder?: boolean;
  authorizedFolderName?: string | null;
  repoScanEnabled?: boolean;
  pptxRedactionEnabled?: boolean;
  caseExhibitEnabled?: boolean;
  onPickDocFiles: () => void;
  onPickFolder: () => void;
  onPickImageFiles: () => void;
  onClose: () => void;
  disabled?: boolean;
  popoverRef?: RefObject<HTMLElement>;
}

export function AddContextPopover({
  open,
  selectedModel,
  hasAuthorizedFolder = false,
  authorizedFolderName,
  repoScanEnabled,
  pptxRedactionEnabled,
  caseExhibitEnabled,
  onPickDocFiles,
  onPickFolder,
  onPickImageFiles,
  onClose,
  disabled = false,
  popoverRef,
}: AddContextPopoverProps) {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const [resolvedCaps, setResolvedCaps] = useState<PackUiCapabilities | null>(null);

  useEffect(() => {
    if (!open) return;
    if (
      repoScanEnabled !== undefined &&
      pptxRedactionEnabled !== undefined &&
      caseExhibitEnabled !== undefined
    ) {
      return;
    }
    let active = true;
    async function resolveCaps() {
      const [catalog, obState] = await Promise.all([
        fetchDomainPacksCatalog(),
        authApi.onboardingState().catch(() => null),
      ]);
      if (!active) return;
      const ws = obState?.workspace;
      const matched = resolveActivePack(catalog.packs, {
        packId: ws?.pack_id ?? null,
        activePackId: catalog.activePackId,
        industryKey: ws?.industry_key ?? null,
        showRepoConnector: ws?.show_repo_connector ?? null,
      });
      setResolvedCaps(matched.ui_capabilities);
    }
    void resolveCaps();
    return () => {
      active = false;
    };
  }, [open, repoScanEnabled, pptxRedactionEnabled, caseExhibitEnabled]);

  if (!open) return null;

  const effectiveRepoScan = repoScanEnabled ?? resolvedCaps?.repo_scan ?? true;
  const effectivePptxRedaction = pptxRedactionEnabled ?? resolvedCaps?.pptx_redaction ?? false;
  const effectiveCaseExhibit = caseExhibitEnabled ?? resolvedCaps?.case_exhibit ?? false;

  const visionSupported = Boolean(selectedModel?.capabilities?.vision);
  const modelDisplayName =
    selectedModel?.label || selectedModel?.model || label("当前模型", "Current model");

  return (
    <section
      ref={popoverRef}
      className="ia-chat-palette ia-minimal-popover cp-add-context-popover"
      aria-label={label("添加本地文件与文件夹上下文", "Add local files & folder context")}
      data-testid="composer-add-context-popover"
    >
      <header className="ia-chat-card-head cp-popover-head">
        <div className="cp-popover-title-group">
          <h3>
            {effectiveRepoScan
              ? label("添加本地上下文", "Add Local Context")
              : label("添加案例资料与图片上下文", "Add Case Deck & Image Context")}
          </h3>
        </div>
        <button
          type="button"
          className="cp-popover-close-btn"
          onClick={onClose}
          aria-label={label("关闭添加上下文面板", "Close Add Context popover")}
        >
          <X size={14} aria-hidden="true" />
        </button>
      </header>

      <div
        className={`cp-ctx-capability-bar ${visionSupported ? "is-multimodal" : "is-text-only"}`}
        data-testid="add-context-multimodal-bar"
      >
        <span>
          {visionSupported
            ? label(
                `🟢 当前模型 ${modelDisplayName} 支持多模态视觉理解（可上传图表/Exhibit 截图与文档）`,
                `🟢 ${modelDisplayName} supports multimodal vision (charts, exhibits, docs ready)`,
              )
            : label(
                effectiveRepoScan
                  ? `🟡 当前模型 ${modelDisplayName} 仅支持纯文本：文档/压缩包/文件夹可用，图片视觉理解不可用`
                  : `🟡 当前模型 ${modelDisplayName} 仅支持纯文本：PPTX/PDF 案例文档可用，Exhibit 图片视觉理解不可用`,
                effectiveRepoScan
                  ? `🟡 ${modelDisplayName} is text-only: docs/archives/folders work; image vision unavailable`
                  : `🟡 ${modelDisplayName} is text-only: PPTX/PDF decks work; exhibit image vision unavailable`,
              )}
        </span>
        {!visionSupported && (
          <Link
            to="/settings?tab=models"
            className="cp-ctx-settings-link"
            data-testid="add-context-models-link"
            onClick={onClose}
          >
            {label("切换模型 →", "Switch model →")}
          </Link>
        )}
      </div>

      <div className="cp-ctx-body">
        <div className="cp-ctx-section">
          <div className="cp-ctx-section-head">
            <strong>
              {effectiveRepoScan
                ? label("本地文件 · 文件夹授权 · 图片", "Local Files · Folder Access · Images")
                : label("案例文稿 · NDA 脱敏上传 · Exhibit 截图", "Case Decks · NDA Redaction · Exhibit Screenshots")}
            </strong>
            <small>{label("仅会话只读访问，不落盘敏感文件", "Session-scoped read-only")}</small>
          </div>

          <div className="cp-ctx-local-grid">
            <button
              type="button"
              className="cp-ctx-upload-btn"
              data-testid="ctx-pick-docs"
              disabled={disabled}
              onClick={() => {
                onClose();
                onPickDocFiles();
              }}
            >
              <FileArchive size={16} aria-hidden="true" />
              <span>
                <strong>
                  {effectivePptxRedaction || effectiveCaseExhibit
                    ? label("选择案例文档 / PPTX", "Case Docs / PPTX")
                    : label("选择文档 / 压缩包", "Docs / Archive")}
                </strong>
                <small>
                  {effectivePptxRedaction || effectiveCaseExhibit
                    ? label("PPTX · PDF · DOCX · MD（支持 NDA 脱敏）", "PPTX · PDF · DOCX · MD (NDA ready)")
                    : "PDF · DOCX · MD · TXT · ZIP"}
                </small>
              </span>
            </button>

            {effectiveRepoScan && (
              <button
                type="button"
                className="cp-ctx-upload-btn"
                data-testid="ctx-pick-folder"
                disabled={disabled}
                onClick={() => {
                  onClose();
                  onPickFolder();
                }}
              >
                <FolderOpen size={16} aria-hidden="true" />
                <span>
                  <strong>
                    {hasAuthorizedFolder
                      ? label("更换授权文件夹", "Change Folder")
                      : label("选择本地文件夹", "Authorize Folder")}
                  </strong>
                  <small>
                    {hasAuthorizedFolder && authorizedFolderName
                      ? label(`已授权：${authorizedFolderName}`, `Active: ${authorizedFolderName}`)
                      : label("授权 Agent 只读访问目录代码与文档", "Grant read-only folder access")}
                  </small>
                </span>
              </button>
            )}

            {effectivePptxRedaction && (
              <Link
                to="/library/projects"
                className="cp-ctx-upload-btn"
                data-testid="ctx-open-nda-upload"
                onClick={onClose}
              >
                <ShieldAlert size={16} aria-hidden="true" />
                <span>
                  <strong>{label("PPTX / PDF 脱敏导入", "NDA Deck Redaction")}</strong>
                  <small>{label("自定义客户名/金额替换并零落盘解析", "Custom find/replace & RAM-only")}</small>
                </span>
              </Link>
            )}

            <button
              type="button"
              className={`cp-ctx-upload-btn${visionSupported ? "" : " is-dim"}`}
              data-testid="add-context-image-btn"
              disabled={disabled || !visionSupported}
              onClick={() => {
                onClose();
                onPickImageFiles();
              }}
            >
              <ImageIcon size={16} aria-hidden="true" />
              <span>
                <strong>
                  {effectiveCaseExhibit
                    ? label("选择 Exhibit / 图表截图", "Exhibit / Chart Images")
                    : label("选择图片截图", "Images / Screenshots")}
                </strong>
                <small>
                  {visionSupported
                    ? label("PNG · JPG · WEBP", "PNG · JPG · WEBP")
                    : label("需多模态模型", "Requires vision model")}
                </small>
              </span>
            </button>
          </div>
        </div>

        <p className="cp-ctx-nl-hint" data-testid="add-context-nl-hint">
          {effectiveRepoScan
            ? label(
                "提示：GitHub 链接、在线网页 URL 以及站内项目/题库/目标 JD，直接用自然语言发在聊天框即可自动识别关联，无需手动挂载。",
                "Tip: Mention GitHub URLs, web links, or workspace projects/questions/JDs directly in chat — they resolve automatically.",
              )
            : label(
                "提示：直接粘贴 Case 背景、财务 Exhibit 数字、网页链接或站内案例档案，直接用自然语言发在聊天框即可自动关联分析。",
                "Tip: Paste case briefs, exhibit metrics, web links, or workspace case records directly in chat — they resolve automatically.",
              )}
        </p>
      </div>
    </section>
  );
}

export default AddContextPopover;

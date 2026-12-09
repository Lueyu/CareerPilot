import { useState } from "react";
import { api, normalizeError } from "../../api/client";
import { useLocale } from "../../i18n";
import { Icon, type IconName } from "../kit/Icon";
import { TactileButton } from "../kit/TactileControls";
import type { ClientEffect, ToolProposalBlock } from "./model";

interface ToolProposalCardProps {
  proposal: ToolProposalBlock;
  disabled?: boolean;
  onUpdated?: (next: ToolProposalBlock) => void;
  onClientEffects?: (effects: ClientEffect[]) => void;
}

const EN_LABEL_MAP: Record<string, string> = {
  标题: "Title",
  标签: "Tags",
  篇幅: "Length",
  记忆类型: "Category",
  候选内容: "Candidate",
  替代旧记忆: "Supersedes",
  "题型 / 难度": "Format / Level",
  主题域: "Topic",
  评测隔离: "Isolation",
};

function localizeTitle(p: ToolProposalBlock, en: boolean): string {
  if (!en) return p.title;
  const args = p.arguments ?? {};
  if (p.tool_name === "propose_study_note" && typeof args.title === "string") {
    return `Save Study Note: "${args.title}"`;
  }
  if (p.tool_name === "propose_memory_candidate" && typeof args.mtype === "string") {
    return `Confirm Memory (${args.mtype})`;
  }
  if (p.tool_name === "propose_practice_question" && typeof args.topic === "string") {
    return `Add Practice Draft (${args.topic} · L${String(args.difficulty ?? 3)})`;
  }
  return p.title;
}

function toolIcon(toolName: string): IconName {
  if (toolName === "propose_study_note") return "file";
  if (toolName === "propose_memory_candidate") return "memory";
  if (toolName === "propose_practice_question") return "target";
  return "sparkles";
}

export function ToolProposalCard({
  proposal,
  disabled = false,
  onUpdated,
  onClientEffects,
}: ToolProposalCardProps) {
  const locale = useLocale();
  const en = locale === "en";
  const copy = (zh: string, enText: string) => (en ? enText : zh);

  const [liveProposal, setLiveProposal] = useState<ToolProposalBlock>(proposal);
  const [submitting, setSubmitting] = useState<"approve" | "reject" | "undo" | null>(null);
  const [confirmInput, setConfirmInput] = useState("");
  const [undone, setUndone] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Sync when parent passes a different invocation or fresher revision from DB
  if (proposal.invocation_id !== liveProposal.invocation_id) {
    setLiveProposal(proposal);
    setErrorMsg(null);
  } else if (submitting === null && proposal.revision > liveProposal.revision) {
    setLiveProposal(proposal);
  }

  const status = liveProposal.status;
  const isPending = status === "PENDING_APPROVAL";
  const isExecuted = status === "EXECUTED" || status === "APPROVED";
  const isRejected = status === "REJECTED";
  const shortIdem = (liveProposal.idempotency_key || "").slice(0, 10);

  const confirmPhrase = (liveProposal.confirm_phrase || "").trim();
  const confirmMatched = !confirmPhrase || confirmInput.trim() === confirmPhrase;
  const riskTier = liveProposal.risk_tier || "TIER-1";

  async function handleAction(kind: "approve" | "reject") {
    if (!isPending || submitting || disabled) return;
    if (kind === "approve" && !confirmMatched) {
      setErrorMsg(copy(`请输入确认口令「${confirmPhrase}」后再批准。`, `Type "${confirmPhrase}" to confirm.`));
      return;
    }
    setSubmitting(kind);
    setErrorMsg(null);
    try {
      const payload: Record<string, unknown> = { expected_revision: liveProposal.revision };
      if (kind === "approve" && confirmPhrase) {
        payload.confirm_text = confirmInput.trim();
      }
      const updated = await api.post<ToolProposalBlock>(
        `/tool-invocations/${liveProposal.invocation_id}/${kind}`,
        payload,
      );
      const merged: ToolProposalBlock = { ...liveProposal, ...updated, type: "tool_proposal" };
      setLiveProposal(merged);
      if (kind === "approve") {
        const effects =
          merged.client_effects ??
          (Array.isArray((merged.result as { client_effects?: ClientEffect[] } | null)?.client_effects)
            ? (merged.result as { client_effects?: ClientEffect[] }).client_effects
            : undefined);
        if (effects?.length && onClientEffects) {
          onClientEffects(effects);
        } else if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
          window.dispatchEvent(new Event("interview-context-changed"));
        }
      }
      onUpdated?.(merged);
    } catch (err) {
      const norm = normalizeError(err);
      setErrorMsg(norm.message || copy("审批操作失败，请重试。", "Action failed. Please try again."));
    } finally {
      setSubmitting(null);
    }
  }

  async function handleUndoExecution() {
    const aid = liveProposal.audit_id ?? (liveProposal.result as { audit_id?: number } | null)?.audit_id;
    if (!aid || submitting || undone || disabled) return;
    setSubmitting("undo");
    setErrorMsg(null);
    try {
      const res = await api.post<{ client_effects?: ClientEffect[] }>(`/config-actions/audit/${aid}/undo`, {});
      setUndone(true);
      if (res?.client_effects?.length && onClientEffects) {
        onClientEffects(res.client_effects);
      } else if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("interview-context-changed"));
      }
    } catch (err) {
      setErrorMsg(normalizeError(err).message || copy("该操作暂不支持撤销或已撤销。", "Undo unavailable."));
    } finally {
      setSubmitting(null);
    }
  }

  const stateTone = isExecuted ? "executed" : isRejected ? "rejected" : "pending";
  const badgeText = isExecuted
    ? copy(`${riskTier} · 已幂等落库`, `${riskTier} · EXECUTED`)
    : isRejected
      ? copy(`${riskTier} · 已驳回`, `${riskTier} · REJECTED`)
      : copy(`${riskTier} · 待人工批准`, `${riskTier} · PENDING APPROVAL`);

  const resultMeta = liveProposal.result ?? null;
  let receiptText: string | null = null;
  if (isExecuted && resultMeta) {
    if (resultMeta.entity === "study_note") {
      receiptText = copy(
        `已写入学习笔记 #${String(resultMeta.note_id ?? "")}（版本 v${String(resultMeta.version_id ?? "")}）`,
        `Saved StudyNote #${String(resultMeta.note_id ?? "")} (v${String(resultMeta.version_id ?? "")})`,
      );
    } else if (resultMeta.entity === "memory_item") {
      receiptText = copy(
        `已确认写入记忆 #${String(resultMeta.memory_id ?? "")}（${String(resultMeta.mtype ?? "")}）`,
        `Confirmed Memory #${String(resultMeta.memory_id ?? "")} (${String(resultMeta.mtype ?? "")})`,
      );
    } else if (resultMeta.entity === "practice_question") {
      receiptText = copy(
        `已加入练习草稿题 ${String(resultMeta.short_code ?? "")}（仅限练习 · 不计入正式考试）`,
        `Added practice draft ${String(resultMeta.short_code ?? "")} (PRACTICE_ONLY · UNCALIBRATED)`,
      );
    }
  }

  return (
    <section
      className={`cp-hitl-card cp-hitl-card--${stateTone}`}
      data-hitl-status={status}
      data-tool-name={liveProposal.tool_name}
      aria-label={localizeTitle(liveProposal, en)}
    >
      <header className="cp-hitl-head">
        <div className="cp-hitl-title-group">
          <span className={`cp-hitl-pill cp-hitl-pill--${stateTone}`}>
            <Icon
              name={isExecuted ? "check" : isRejected ? "close" : toolIcon(liveProposal.tool_name)}
              size={12}
            />
            <span className="cp-tabular">{badgeText}</span>
          </span>
          <h4 className="cp-hitl-title">{localizeTitle(liveProposal, en)}</h4>
        </div>
        {shortIdem ? (
          <span
            className="cp-hitl-idem cp-tabular"
            title={copy(
              `幂等键 SHA-256：${liveProposal.idempotency_key}`,
              `Idempotency SHA-256: ${liveProposal.idempotency_key}`,
            )}
          >
            {`IDEM ${shortIdem}`}
          </span>
        ) : null}
      </header>

      {liveProposal.summary ? (
        <p className="cp-hitl-summary">{liveProposal.summary}</p>
      ) : null}

      {liveProposal.preview_fields && liveProposal.preview_fields.length > 0 ? (
        <dl className="cp-hitl-fields">
          {liveProposal.preview_fields.map((field, idx) => (
            <div key={`${field.label}-${idx}`} className="cp-hitl-field-row">
              <dt>{en ? (EN_LABEL_MAP[field.label] ?? field.label) : field.label}</dt>
              <dd>{en && field.value === "无" ? "None" : field.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}

      {liveProposal.diff_fields && liveProposal.diff_fields.length > 0 ? (
        <dl className="cp-hitl-fields cp-hitl-diffs">
          {liveProposal.diff_fields.map((diff, idx) => (
            <div key={`${diff.label}-${idx}`} className="cp-hitl-field-row">
              <dt>{diff.label}</dt>
              <dd>
                <span className="cp-hitl-diff-before">{diff.before}</span>
                <span className="cp-hitl-diff-arrow"> → </span>
                <span className="cp-hitl-diff-after">{diff.after}</span>
              </dd>
            </div>
          ))}
        </dl>
      ) : null}

      {isPending && confirmPhrase ? (
        <label className="cp-hitl-confirm-box">
          <span>
            {copy(
              `高危确认：请输入「${confirmPhrase}」以解锁执行`,
              `Destructive guard: type "${confirmPhrase}" to enable approval`,
            )}
          </span>
          <input
            type="text"
            value={confirmInput}
            onChange={(e) => setConfirmInput(e.target.value)}
            placeholder={confirmPhrase}
            disabled={disabled || submitting !== null}
          />
        </label>
      ) : null}

      {errorMsg ? (
        <p className="cp-hitl-error" role="alert">
          {errorMsg}
        </p>
      ) : null}

      <footer className="cp-hitl-foot" aria-live="polite">
        {isPending ? (
          <>
            <span className="cp-hitl-governance-hint">
              {copy(
                "人工确认前不会写入数据库；重复点击受幂等键保护。",
                "No database mutation until approved; idempotency key prevents duplicate writes.",
              )}
            </span>
            <div className="cp-hitl-actions">
              <TactileButton
                variant="secondary"
                size="sm"
                disabled={disabled || submitting !== null}
                onClick={() => void handleAction("reject")}
              >
                {submitting === "reject"
                  ? copy("驳回中…", "Rejecting…")
                  : copy("驳回提案", "Reject")}
              </TactileButton>
              <TactileButton
                variant="primary"
                size="sm"
                leadingIcon={<Icon name="check" size={13} />}
                disabled={disabled || submitting !== null || !confirmMatched}
                onClick={() => void handleAction("approve")}
              >
                {submitting === "approve"
                  ? copy("执行中…", "Executing…")
                  : copy("批准执行", "Approve & Save")}
              </TactileButton>
            </div>
          </>
        ) : isExecuted ? (
          <div className="cp-hitl-receipt cp-hitl-receipt--executed">
            <Icon name="check" size={14} />
            <span>
              {undone
                ? copy("已撤销该配置变更。", "Configuration change reverted.")
                : (receiptText ?? copy("提案已幂等执行。", "Proposal executed idempotently."))}
            </span>
            {!undone && (liveProposal.audit_id ?? (liveProposal.result as { audit_id?: number } | null)?.audit_id) ? (
              <TactileButton
                variant="secondary"
                size="sm"
                disabled={disabled || submitting !== null}
                onClick={() => void handleUndoExecution()}
              >
                {submitting === "undo" ? copy("撤销中…", "Reverting…") : copy("撤销", "Undo")}
              </TactileButton>
            ) : null}
          </div>
        ) : (
          <div className="cp-hitl-receipt cp-hitl-receipt--rejected">
            <Icon name="close" size={14} />
            <span>{copy("已驳回该写库提案，未产生任何数据改动。", "Proposal rejected; zero data changes made.")}</span>
          </div>
        )}
      </footer>
    </section>
  );
}

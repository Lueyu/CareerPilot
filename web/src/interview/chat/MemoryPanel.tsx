import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../../api/client";
import { useLocale } from "../../i18n";
import { Icon } from "../kit/Icon";
import { TactileButton } from "../kit/TactileControls";
import { errorText, type ChatSource } from "./model";

export interface MemoryPanelProps {
  sources: ChatSource[];
  onClose?: () => void;
  embedded?: boolean;
  onPendingCountChange?: (count: number) => void;
  refreshTrigger?: number;
}

type Label = (zh: string, en: string) => string;
type ProvenanceKind = "repo" | "user" | "score" | "ai";
type EditBucket = "pending" | "active";
type EditTarget = { id: number; bucket: EditBucket };

interface MemoryDebugInfo {
  slot?: string;
  semantic_topic?: string;
  nli_decision?: string;
  nli_rationale?: string;
  cosine_similarity?: number;
  extract_confidence?: number;
  extractor_version?: string;
  nli_version?: string;
}

interface MemoryMeta {
  goal_id?: number;
  scope?: string;
  change_reason?: string;
  [key: string]: unknown;
}

interface RawMemoryItem {
  id: number;
  mtype: string;
  content: string;
  source?: string;
  source_ref?: string | null;
  extract_confidence?: number | null;
  status: string;
  revision?: number;
  freshness?: string | null;
  meta?: MemoryMeta | null;
  supersedes_id?: number | null;
  goal_id?: number;
  change_reason?: string | null;
  _debug?: MemoryDebugInfo | null;
}

interface CandidateDetail {
  id: number;
  mtype?: string;
  content: string;
  source?: string;
  source_ref?: string | null;
  status?: string;
  revision?: number;
  freshness?: string | null;
  change_reason?: string | null;
}

interface MemoryEntry {
  id: number;
  mtype: string;
  content: string;
  source: string;
  source_ref?: string | null;
  extract_confidence?: number | null;
  status: string;
  revision?: number;
  freshness?: string | null;
  meta?: MemoryMeta | null;
  supersedes_id?: number | null;
  goal_id?: number;
  change_reason?: string | null;
  _debug?: MemoryDebugInfo | null;
}

interface BatchReviewResult {
  id?: number;
  status?: string;
  revision?: number;
  error?: string;
}

type LoadState =
  { kind: "loading" } | { kind: "error"; error: string } | { kind: "ready"; items: MemoryEntry[] };

type Focusable = {
  focus?: () => void;
  isConnected?: boolean;
};

const PROJECT_TYPES = new Set(["ProjectUnderstanding", "ProjectIssue"]);
const LEARNING_TYPES = new Set(["LearningObservation", "LearningPreference"]);
const BATCH_OK_STATUSES = new Set(["CONFIRMED", "IGNORED", "ACTIVE", "DISMISSED", "SUCCESS"]);

function isPendingStatus(status: string): boolean {
  return status === "CANDIDATE" || status === "PENDING_REVIEW";
}

function isStaleFreshness(freshness?: string | null): boolean {
  return Boolean(freshness && freshness !== "CURRENT");
}

function positiveGoalId(item: MemoryEntry): number | null {
  const raw = item.meta?.goal_id ?? item.goal_id;
  return typeof raw === "number" && Number.isFinite(raw) && raw > 0 ? raw : null;
}

function resolveProvenance(item: MemoryEntry): ProvenanceKind {
  const source = (item.source || "").trim().toLowerCase();
  const scope = typeof item.meta?.scope === "string" ? item.meta.scope.trim().toLowerCase() : "";
  const mtype = item.mtype || "";

  if (source === "repository_observation" || scope === "repository_observation") return "repo";
  if (source === "independent_score") return "score";
  if (source === "user_statement") return "user";
  if (source === "ai_draft" || source === "extracted" || source === "dialog_import") return "ai";

  if (PROJECT_TYPES.has(mtype)) return "repo";
  if (mtype === "LearningObservation" || mtype === "Assessment") return "score";
  if (mtype === "UserFact" || mtype === "Preference" || source === "user") return "user";

  return "ai";
}

function mergeMemoryItems(
  rawMemories: RawMemoryItem[],
  rawCandidates: CandidateDetail[],
): MemoryEntry[] {
  const candidateMap = new Map<number, CandidateDetail>();
  for (const candidate of rawCandidates) {
    if (typeof candidate?.id === "number") {
      candidateMap.set(candidate.id, candidate);
    }
  }

  const seen = new Set<number>();
  const merged: MemoryEntry[] = [];

  for (const item of rawMemories) {
    seen.add(item.id);
    const detail = candidateMap.get(item.id);
    merged.push({
      id: item.id,
      mtype: item.mtype,
      content: item.content,
      source: item.source ?? detail?.source ?? "",
      source_ref: item.source_ref ?? detail?.source_ref ?? null,
      extract_confidence: item.extract_confidence ?? null,
      status: item.status || detail?.status || "CANDIDATE",
      revision: detail?.revision ?? item.revision,
      freshness: detail?.freshness ?? item.freshness ?? null,
      meta: item.meta ?? null,
      supersedes_id: item.supersedes_id ?? null,
      goal_id: item.goal_id,
      change_reason:
        detail?.change_reason ?? item.meta?.change_reason ?? item.change_reason ?? null,
      _debug: item._debug ?? null,
    });
  }

  for (const detail of rawCandidates) {
    if (seen.has(detail.id)) continue;
    const status = detail.status || "PENDING_REVIEW";
    if (!isPendingStatus(status)) continue;
    merged.push({
      id: detail.id,
      mtype: detail.mtype || "ProjectUnderstanding",
      content: detail.content,
      source: detail.source || "repository_observation",
      source_ref: detail.source_ref ?? null,
      extract_confidence: null,
      status,
      revision: detail.revision ?? 1,
      freshness: detail.freshness ?? "CURRENT",
      meta: detail.change_reason ? { change_reason: detail.change_reason } : null,
      change_reason: detail.change_reason ?? null,
    });
  }

  return merged;
}

export function MemoryPanel({
  sources,
  onClose,
  embedded = false,
  onPendingCountChange,
  refreshTrigger,
}: MemoryPanelProps) {
  const english = useLocale() === "en";
  const label: Label = useCallback((zh, en) => (english ? en : zh), [english]);

  const modalRef = useRef<HTMLDialogElement>(null);
  const mountedRef = useRef(true);
  const loadSeqRef = useRef(0);
  const controllerRef = useRef<AbortController | null>(null);
  const inFlightIdsRef = useRef<Set<number>>(new Set());
  const pendingCountCbRef = useRef(onPendingCountChange);
  pendingCountCbRef.current = onPendingCountChange;
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const backdropPointerDownRef = useRef(false);
  const closingProgrammaticallyRef = useRef(false);

  const [state, setState] = useState<LoadState>({ kind: "loading" });
  const [busyIds, setBusyIds] = useState<Set<number>>(() => new Set());
  const [editingTarget, setEditingTarget] = useState<EditTarget | null>(null);
  const editingTargetRef = useRef<EditTarget | null>(null);
  editingTargetRef.current = editingTarget;
  const [editDraft, setEditDraft] = useState("");
  const [actionError, setActionError] = useState("");

  const setEditing = useCallback((next: EditTarget | null, draft = "") => {
    editingTargetRef.current = next;
    setEditingTarget(next);
    setEditDraft(draft);
  }, []);

  useEffect(() => {
    if (embedded) return;
    const dialog = modalRef.current;
    const prevFocused =
      typeof document !== "undefined" ? (document.activeElement as Focusable | null) : null;

    if (dialog && !dialog.open) {
      dialog.showModal?.();
    }

    return () => {
      backdropPointerDownRef.current = false;
      if (dialog?.open) {
        closingProgrammaticallyRef.current = true;
        try {
          dialog.close?.();
        } finally {
          closingProgrammaticallyRef.current = false;
        }
      }
      if (prevFocused && prevFocused.isConnected !== false) {
        prevFocused.focus?.();
      }
    };
  }, [embedded]);

  const loadMemories = useCallback(
    async (showSpinner = false) => {
      controllerRef.current?.abort();
      const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
      controllerRef.current = controller;
      const seq = ++loadSeqRef.current;
      if (showSpinner) {
        setActionError("");
        setState({ kind: "loading" });
      }

      try {
        const [memoryRes, candidatesRes] = await Promise.all([
          api.get<{ items?: RawMemoryItem[] }>("/memory", controller?.signal),
          api
            .get<{ items?: CandidateDetail[] }>("/memory-candidates", controller?.signal)
            .catch(() => ({ items: [] as CandidateDetail[] })),
        ]);

        if (!mountedRef.current || seq !== loadSeqRef.current || controller?.signal.aborted) return;

        const rawMemories = Array.isArray(memoryRes?.items) ? memoryRes.items : [];
        const rawCandidates = Array.isArray(candidatesRes?.items) ? candidatesRes.items : [];
        const merged = mergeMemoryItems(rawMemories, rawCandidates);

        const currentEdit = editingTargetRef.current;
        if (currentEdit) {
          const reloaded = merged.find((entry) => entry.id === currentEdit.id);
          const stillInBucket =
            reloaded != null &&
            (currentEdit.bucket === "pending"
              ? isPendingStatus(reloaded.status)
              : reloaded.status === "ACTIVE");
          if (!stillInBucket) {
            setEditing(null, "");
          }
        }

        setState({ kind: "ready", items: merged });
        pendingCountCbRef.current?.(merged.filter((item) => isPendingStatus(item.status)).length);
      } catch (err) {
        if (!mountedRef.current || seq !== loadSeqRef.current || controller?.signal.aborted) return;
        setState({ kind: "error", error: errorText(err) });
      }
    },
    [setEditing],
  );

  const lastRefreshTriggerRef = useRef(refreshTrigger);

  useEffect(() => {
    mountedRef.current = true;
    void loadMemories(true);
    return () => {
      mountedRef.current = false;
      controllerRef.current?.abort();
    };
  }, [loadMemories]);

  useEffect(() => {
    if (refreshTrigger !== undefined && refreshTrigger !== lastRefreshTriggerRef.current) {
      lastRefreshTriggerRef.current = refreshTrigger;
      void loadMemories(false);
    }
  }, [refreshTrigger, loadMemories]);

  const pendingItems = useMemo(
    () =>
      state.kind === "ready" ? state.items.filter((item) => isPendingStatus(item.status)) : [],
    [state],
  );
  const activeItems = useMemo(
    () => (state.kind === "ready" ? state.items.filter((item) => item.status === "ACTIVE") : []),
    [state],
  );

  function provenanceLabel(kind: ProvenanceKind): string {
    if (kind === "repo") return label("仓库观察", "Repo observation");
    if (kind === "user") return label("用户自述", "User statement");
    if (kind === "score") return label("独立评分", "Independent score");
    return label("AI 草稿", "AI draft");
  }

  function startEdit(item: MemoryEntry, bucket: EditBucket) {
    setActionError("");
    setEditing({ id: item.id, bucket }, item.content);
  }

  function cancelEdit() {
    setEditing(null, "");
  }

  async function withItemBusy(id: number, fn: () => Promise<void>) {
    if (inFlightIdsRef.current.has(id)) return;
    inFlightIdsRef.current.add(id);
    setBusyIds(new Set(inFlightIdsRef.current));
    setActionError("");
    try {
      await fn();
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(errorText(err));
      if (err instanceof ApiError && (err.status === 404 || err.status === 409)) {
        await loadMemories(false);
      }
    } finally {
      inFlightIdsRef.current.delete(id);
      if (mountedRef.current) {
        setBusyIds(new Set(inFlightIdsRef.current));
      }
    }
  }

  async function handleBatchOutcome(
    response: { results?: BatchReviewResult[] } | undefined,
    itemId: number,
  ): Promise<boolean> {
    if (!mountedRef.current) return false;
    const results = Array.isArray(response?.results) ? response.results : [];
    const result = results.find((entry) => entry?.id === itemId) ?? results[0];
    const succeeded = Boolean(
      result && result.id === itemId && !result.error && BATCH_OK_STATUSES.has(result.status ?? ""),
    );
    if (!succeeded) {
      const fallbackMsg =
        result?.status === "CONFLICT"
          ? label(
              "候选记忆版本或来源已变化，已重新加载最新状态。",
              "Candidate version or source changed. Reloaded latest state.",
            )
          : result?.status === "NOT_FOUND"
            ? label(
                "该候选记忆已不存在，已刷新列表。",
                "Candidate no longer exists. List refreshed.",
              )
            : label(
                "候选记忆审核未成功，请检查后重试。",
                "Candidate review failed. Please try again.",
              );
      setActionError(result?.error || fallbackMsg);
      if (editingTargetRef.current?.id === itemId && result?.status === "NOT_FOUND") {
        setEditing(null, "");
      }
      await loadMemories(false);
      return false;
    }
    return true;
  }

  async function finalizeMutation(itemId: number) {
    if (!mountedRef.current) return;
    if (editingTargetRef.current?.id === itemId) {
      setEditing(null, "");
    }
    await loadMemories(false);
    if (mountedRef.current) {
      window.dispatchEvent(new Event("interview-context-changed"));
    }
  }

  async function reviewCandidate(
    item: MemoryEntry,
    action: "confirm" | "ignore",
    editedContent?: string,
  ) {
    const trimmedEdit = editedContent !== undefined ? editedContent.trim() : undefined;
    if (editedContent !== undefined && !trimmedEdit) {
      setActionError(label("记忆内容不能为空。", "Memory content cannot be empty."));
      return;
    }
    const changedEdit =
      trimmedEdit && trimmedEdit !== item.content.trim() ? trimmedEdit : undefined;

    await withItemBusy(item.id, async () => {
      if (PROJECT_TYPES.has(item.mtype)) {
        const entry: {
          candidate_id: number;
          expected_revision: number;
          action: "confirm" | "ignore";
          edited_content?: string;
        } = {
          candidate_id: item.id,
          expected_revision: item.revision ?? 1,
          action,
        };
        if (action === "confirm" && changedEdit) {
          entry.edited_content = changedEdit;
        }
        const res = await api.post<{ results?: BatchReviewResult[] }>("/memory-candidates/review", {
          items: [entry],
        });
        const ok = await handleBatchOutcome(res, item.id);
        if (ok) await finalizeMutation(item.id);
        return;
      }

      if (LEARNING_TYPES.has(item.mtype)) {
        const goalId = positiveGoalId(item);
        if (goalId === null) {
          if (action === "ignore") {
            await api.del(`/memory/${item.id}`);
            await finalizeMutation(item.id);
          } else {
            setActionError(
              label(
                "该学习记忆缺少所属学习目标编号，无法批准入库，请刷新后重试。",
                "This learning memory is missing its learning goal ID and cannot be approved.",
              ),
            );
          }
          return;
        }
        const entry: {
          candidate_id: number;
          expected_revision: number;
          action: "confirm" | "ignore";
          edited_content?: string;
        } = {
          candidate_id: item.id,
          expected_revision: item.revision ?? 1,
          action,
        };
        if (action === "confirm" && changedEdit) {
          entry.edited_content = changedEdit;
        }
        const res = await api.post<{ results?: BatchReviewResult[] }>(
          `/learning/goals/${goalId}/memory-review`,
          { items: [entry] },
        );
        const ok = await handleBatchOutcome(res, item.id);
        if (ok) await finalizeMutation(item.id);
        return;
      }

      // General CANDIDATE memory
      if (action === "ignore") {
        await api.del(`/memory/${item.id}`);
        await finalizeMutation(item.id);
        return;
      }

      await api.post(`/memory/${item.id}/confirm`);
      if (changedEdit) {
        try {
          await api.post(`/memory/${item.id}/correct`, { content: changedEdit });
        } catch (err) {
          if (mountedRef.current) {
            if (editingTargetRef.current?.id === item.id) {
              setEditing(null, "");
            }
            setActionError(
              label(
                `候选记忆已批准入库，但保存修改失败：${errorText(err)}`,
                `Candidate was approved, but saving edits failed: ${errorText(err)}`,
              ),
            );
            await loadMemories(false);
            if (mountedRef.current) {
              window.dispatchEvent(new Event("interview-context-changed"));
            }
          }
          return;
        }
      }
      await finalizeMutation(item.id);
    });
  }

  async function saveActiveCorrection(item: MemoryEntry) {
    const trimmed = editDraft.trim();
    if (!trimmed) {
      setActionError(label("记忆内容不能为空。", "Memory content cannot be empty."));
      return;
    }
    await withItemBusy(item.id, async () => {
      const payload: { content: string; expected_revision?: number } = { content: trimmed };
      if (item.revision !== undefined) {
        payload.expected_revision = item.revision;
      }
      await api.post(`/memory/${item.id}/correct`, payload);
      await finalizeMutation(item.id);
    });
  }

  async function removeActiveMemory(item: MemoryEntry) {
    await withItemBusy(item.id, async () => {
      await api.del(`/memory/${item.id}`);
      await finalizeMutation(item.id);
    });
  }

  const content = (
    <div className="ia-chat-memory-body">
      <header className="ia-chat-card-head ia-memory-header">
        <div className="ia-memory-header-title">
          <span className="ia-memory-header-icon" aria-hidden="true">
            <Icon name="memory" size={16} />
          </span>
          <h2>{label("对话记忆与审核", "Memory & candidate review")}</h2>
        </div>
        {!embedded && onClose && (
          <button
            type="button"
            className="ia-memory-close"
            onClick={onClose}
            aria-label={label("关闭记忆", "Close memory")}
          >
            <Icon name="close" size={16} />
          </button>
        )}
      </header>

      {actionError && (
        <p role="alert" className="ia-memory-alert">
          {actionError}
        </p>
      )}

      {state.kind === "loading" && (
        <p role="status" className="ia-memory-status">
          {label("正在读取记忆…", "Loading memories…")}
        </p>
      )}

      {state.kind === "error" && (
        <div role="alert" className="ia-memory-alert-box">
          <p>{state.error}</p>
          <TactileButton variant="secondary" size="sm" onClick={() => void loadMemories(true)}>
            {label("重试", "Retry")}
          </TactileButton>
        </div>
      )}

      {state.kind === "ready" && (
        <>
          <section className="ia-memory-section" data-memory-section="pending">
            <div className="ia-memory-section-head">
              <h3>{label("待审核候选记忆", "Pending candidate review")}</h3>
              <span className="ia-memory-pill cp-tabular">{pendingItems.length}</span>
            </div>
            <p className="ia-memory-section-desc">
              {label(
                "仅经你批准的候选记忆才会进入工作区长期记忆并参与个性化教练建议。",
                "Only candidates you approve enter active workspace memory for personalized coaching.",
              )}
            </p>
            {pendingItems.length ? (
              <ul className="ia-memory-list">
                {pendingItems.map((item) => {
                  const provenance = resolveProvenance(item);
                  const stale = isStaleFreshness(item.freshness);
                  const isBusy = busyIds.has(item.id);
                  const isEditing =
                    editingTarget?.id === item.id && editingTarget.bucket === "pending";
                  const debugInfo = item._debug ?? null;
                  const debugConf =
                    debugInfo && typeof (debugInfo.extract_confidence ?? item.extract_confidence) === "number"
                      ? `${Math.round((debugInfo.extract_confidence ?? item.extract_confidence ?? 0) * 100)}%`
                      : null;
                  const debugSummary = debugInfo
                    ? [
                        debugInfo.nli_decision,
                        debugInfo.semantic_topic ?? debugInfo.slot,
                        typeof debugInfo.cosine_similarity === "number"
                          ? `sim ${debugInfo.cosine_similarity.toFixed(2)}`
                          : null,
                        debugConf,
                      ]
                        .filter(Boolean)
                        .join(" · ")
                    : null;

                  return (
                    <li
                      key={item.id}
                      className="ia-memory-card is-pending"
                      data-memory-id={item.id}
                    >
                      <div className="ia-memory-card-meta">
                        <span className="ia-source-badge" data-source-kind={provenance}>
                          {provenanceLabel(provenance)}
                        </span>
                        {stale && (
                          <span className="ia-memory-freshness-warn" data-freshness="stale">
                            {label("来源已变化，需复核", "Needs review — source changed")}
                          </span>
                        )}
                        {debugSummary && (
                          <span className="ia-memory-confidence cp-tabular" data-memory-debug="true">
                            {debugSummary}
                          </span>
                        )}
                      </div>

                      {isEditing ? (
                        <div className="ia-memory-edit-box">
                          <textarea
                            className="ia-memory-textarea"
                            aria-label={label("编辑候选记忆内容", "Edit candidate memory content")}
                            rows={3}
                            value={editDraft}
                            disabled={isBusy}
                            onChange={(event) => setEditDraft(event.target.value)}
                          />
                          <div className="ia-memory-card-actions">
                            <TactileButton
                              variant="primary"
                              size="sm"
                              disabled={isBusy || stale || !editDraft.trim()}
                              onClick={() => void reviewCandidate(item, "confirm", editDraft)}
                            >
                              {label("保存并批准", "Save & approve")}
                            </TactileButton>
                            <TactileButton
                              variant="ghost"
                              size="sm"
                              disabled={isBusy}
                              onClick={cancelEdit}
                            >
                              {label("取消", "Cancel")}
                            </TactileButton>
                          </div>
                        </div>
                      ) : (
                        <>
                          <p className="ia-memory-content">{item.content}</p>
                          {item.change_reason && (
                            <p className="ia-memory-reason">{item.change_reason}</p>
                          )}
                          <div className="ia-memory-card-actions">
                            <TactileButton
                              variant="primary"
                              size="sm"
                              disabled={isBusy || stale}
                              onClick={() => void reviewCandidate(item, "confirm")}
                            >
                              {label("批准入库", "Approve")}
                            </TactileButton>
                            <TactileButton
                              variant="secondary"
                              size="sm"
                              disabled={isBusy || stale}
                              onClick={() => startEdit(item, "pending")}
                            >
                              {label("编辑", "Edit")}
                            </TactileButton>
                            <TactileButton
                              variant="ghost"
                              size="sm"
                              disabled={isBusy}
                              onClick={() => void reviewCandidate(item, "ignore")}
                            >
                              {label("驳回", "Reject")}
                            </TactileButton>
                          </div>
                        </>
                      )}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="ia-memory-empty">
                {label("当前没有待审核的候选记忆。", "No pending candidates awaiting review.")}
              </p>
            )}
          </section>

          <section className="ia-memory-section" data-memory-section="active">
            <div className="ia-memory-section-head">
              <h3>{label("已确认记忆", "Confirmed active memories")}</h3>
              <span className="ia-memory-pill cp-tabular">{activeItems.length}</span>
            </div>
            <p className="ia-memory-section-desc">
              {label(
                "可随时纠正表述或移除不再适用的记忆；本轮实际引用以来源区为准。",
                "Edit or remove active memories anytime; check sources below for what this turn used.",
              )}
            </p>
            {activeItems.length ? (
              <ul className="ia-memory-list">
                {activeItems.map((item) => {
                  const provenance = resolveProvenance(item);
                  const stale = isStaleFreshness(item.freshness);
                  const isBusy = busyIds.has(item.id);
                  const isEditing =
                    editingTarget?.id === item.id && editingTarget.bucket === "active";

                  return (
                    <li key={item.id} className="ia-memory-card is-active" data-memory-id={item.id}>
                      <div className="ia-memory-card-meta">
                        <span className="ia-source-badge" data-source-kind={provenance}>
                          {provenanceLabel(provenance)}
                        </span>
                        {stale && (
                          <span className="ia-memory-freshness-warn" data-freshness="stale">
                            {label("来源待复核", "Needs review")}
                          </span>
                        )}
                      </div>

                      {isEditing ? (
                        <div className="ia-memory-edit-box">
                          <textarea
                            className="ia-memory-textarea"
                            aria-label={label("编辑已确认记忆内容", "Edit active memory content")}
                            rows={3}
                            value={editDraft}
                            disabled={isBusy}
                            onChange={(event) => setEditDraft(event.target.value)}
                          />
                          <div className="ia-memory-card-actions">
                            <TactileButton
                              variant="primary"
                              size="sm"
                              disabled={isBusy || !editDraft.trim()}
                              onClick={() => void saveActiveCorrection(item)}
                            >
                              {label("保存", "Save")}
                            </TactileButton>
                            <TactileButton
                              variant="ghost"
                              size="sm"
                              disabled={isBusy}
                              onClick={cancelEdit}
                            >
                              {label("取消", "Cancel")}
                            </TactileButton>
                          </div>
                        </div>
                      ) : (
                        <>
                          <p className="ia-memory-content">{item.content}</p>
                          {item.source_ref && (
                            <small className="ia-memory-ref cp-tabular">{item.source_ref}</small>
                          )}
                          <div className="ia-memory-card-actions">
                            <TactileButton
                              variant="secondary"
                              size="sm"
                              disabled={isBusy}
                              onClick={() => startEdit(item, "active")}
                            >
                              {label("编辑", "Edit")}
                            </TactileButton>
                            <TactileButton
                              variant="ghost"
                              size="sm"
                              disabled={isBusy}
                              onClick={() => void removeActiveMemory(item)}
                            >
                              {label("移除", "Remove")}
                            </TactileButton>
                          </div>
                        </>
                      )}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="ia-memory-empty">
                {label(
                  "此工作区还没有已确认的记忆条目。",
                  "No confirmed memories in this workspace yet.",
                )}
              </p>
            )}
          </section>
        </>
      )}

      <section className="ia-memory-section" data-memory-section="sources">
        <div className="ia-memory-section-head">
          <h3>{label("当前对话引用来源", "Current conversation sources")}</h3>
          <span className="ia-memory-pill cp-tabular">{sources.length}</span>
        </div>
        <p className="ia-memory-section-desc">
          {label(
            "这些条目来自本轮回复记录，可用于核对建议引用了哪些材料。",
            "Items referenced by the latest reply so you can verify what evidence was used.",
          )}
        </p>
        {sources.length ? (
          <ul className="ia-memory-sources-list">
            {sources.map((source, index) => (
              <li
                key={source.kind + ":" + source.id + ":" + index}
                className="ia-memory-source-item"
              >
                <strong>{source.label}</strong>
                {source.text && <p>{source.text}</p>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="ia-memory-empty">
            {label("当前回复暂无可显示的来源。", "No sources available for the current reply.")}
          </p>
        )}
      </section>
    </div>
  );

  if (embedded) {
    return (
      <section
        className="ia-chat-memory-embedded"
        aria-label={label("对话记忆与审核", "Memory & candidate review")}
      >
        {content}
      </section>
    );
  }

  return (
    <dialog
      ref={modalRef}
      className="ia-chat-memory"
      aria-label={label("对话记忆与审核", "Memory & candidate review")}
      onClose={() => {
        if (!closingProgrammaticallyRef.current) {
          onCloseRef.current?.();
        }
      }}
      onMouseDown={(event) => {
        backdropPointerDownRef.current = event.target === event.currentTarget;
      }}
      onClick={(event) => {
        const shouldClose = backdropPointerDownRef.current && event.target === event.currentTarget;
        backdropPointerDownRef.current = false;
        if (shouldClose) onCloseRef.current?.();
      }}
    >
      {content}
    </dialog>
  );
}

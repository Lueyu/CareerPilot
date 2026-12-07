import { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import { UnifiedProse } from "../kit/UnifiedProse";
import { useTaskCenter } from "../tasks/TaskCenterContext";
import {
  ButtonLink,
  chatLink,
  chatPromptLink,
  dateText,
  Icon,
  matches,
  PageTitle,
  QueryState,
  reveal,
  Row,
  Search,
  type Items,
  useAction,
  useRead,
} from "./ui";

export type AdmittedCurationItem = {
  id: number;
  question_id?: number;
  short_code?: string;
  title: string;
  topic?: string;
  qtype?: string;
  difficulty?: number;
  company?: string | null;
  role?: string | null;
  tags?: string[];
  trace_id: number;
  task_id?: string | null;
  ai_action: "ADMIT" | "ADAPT" | string;
  confidence?: number | null;
  ai_rationale?: string | null;
  matched_project?: string | null;
  adapted_prompt?: string | null;
  answer_markdown?: string | null;
  explicit_reward?: number;
  created_at?: string | null;
};

export type FilteredCurationItem = {
  trace_id: number;
  task_id?: string | null;
  source_kind?: string | null;
  title: string;
  raw_question?: Record<string, unknown>;
  ai_action: string;
  confidence?: number | null;
  ai_rationale?: string | null;
  explicit_reward?: number;
  created_at?: string | null;
};

export type AdmittedCurationPayload = {
  items: AdmittedCurationItem[];
  total?: number;
};

export type FilteredCurationPayload = {
  items: FilteredCurationItem[];
  total?: number;
  window_days?: number;
};

export type InterviewSet = {
  id: string;
  import_id: number;
  title: string;
  project_name: string;
  questions?: { id?: number; item_id: number; title: string }[];
};

function formatConfidence(confidence?: number | null): string | null {
  if (typeof confidence !== "number" || !Number.isFinite(confidence)) return null;
  const pct = confidence <= 1 ? Math.round(confidence * 100) : Math.round(confidence);
  return `${Math.max(0, Math.min(100, pct))}%`;
}

function actionLabel(action: string): string {
  if (action === "ADAPT") return "ADAPT · 结合项目改写";
  if (action === "ADMIT") return "ADMIT · 精准入库";
  return action || "ADMIT";
}

function AsyncImportModal({
  onClose,
  onSubmitted,
}: {
  onClose: () => void;
  onSubmitted: () => void;
}) {
  const [pastedText, setPastedText] = useState("");
  const [url, setUrl] = useState("");
  const [company, setCompany] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const action = useAction();

  const canSubmit = Boolean(pastedText.trim() || url.trim() || files.length > 0) && files.length <= 12;

  function addFiles(list: FileList | null) {
    if (!list || list.length === 0) return;
    const incoming = Array.from(list);
    setFiles((prev) => [...prev, ...incoming].slice(0, 12));
  }

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!canSubmit || action.busy) return;
    void action.run(async () => {
      if (files.length > 0) {
        const form = new FormData();
        if (pastedText.trim()) form.set("pasted_text", pastedText.trim());
        if (url.trim()) form.set("url", url.trim());
        if (company.trim()) form.set("company", company.trim());
        form.set("source_kind", "file");
        files.forEach((file) => form.append("files", file));
        await api.upload("/tasks/import-interview-notes", form);
      } else {
        await api.post("/tasks/import-interview-notes", {
          pasted_text: pastedText.trim(),
          url: url.trim() || undefined,
          company: company.trim() || undefined,
          source_kind: url.trim() && !pastedText.trim() ? "url" : "text",
        });
      }
      onSubmitted();
    });
  }

  return (
    <section
      className="ial-inset cp-async-import-panel"
      role="dialog"
      aria-label="异步导入面经"
      data-testid="async-import-modal"
      ref={reveal}
    >
      <div className="cp-async-import-head">
        <div>
          <h3>异步导入面经</h3>
          <p className="ial-muted">
            提交后立即转入后台队列解析、智能去重并按你的项目与目标岗位自主入库，无需停留在当前页面等待。
          </p>
        </div>
        <button type="button" className="ial-button" disabled={action.busy} onClick={onClose}>
          关闭
        </button>
      </div>

      <form className="ial-form" onSubmit={handleSubmit}>
        <div
          className={`cp-import-dropzone${dragging ? " is-dragging" : ""}`}
          data-testid="import-notes-dropzone"
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            addFiles(event.dataTransfer.files);
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            hidden
            data-testid="import-notes-file-input"
            aria-label="上传面经文件"
            accept=".pdf,.docx,.md,.markdown,.txt,.jpg,.jpeg,.png,.webp"
            onChange={(event) => addFiles(event.target.files)}
          />
          <strong>拖拽面经文件到此处，或点击选择上传</strong>
          <small>支持 PDF · DOCX · Markdown · 截图图片（最多 12 个文件）</small>
          {files.length > 0 && (
            <div className="cp-pill-row">
              {files.map((file, idx) => (
                <span key={`${file.name}-${idx}`} className="cp-stack-pill">
                  {file.name}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="ial-fields">
          <label>
            面经链接（可选）
            <input
              type="url"
              aria-label="面经链接"
              data-testid="import-notes-url"
              placeholder="https://..."
              value={url}
              onChange={(event) => setUrl(event.target.value)}
            />
          </label>
          <label>
            来源公司 / 场次（可选）
            <input
              aria-label="来源公司"
              placeholder="例如：字节跳动 AI Lab 一面"
              maxLength={80}
              value={company}
              onChange={(event) => setCompany(event.target.value)}
            />
          </label>
        </div>

        <label>
          粘贴面经原文（可选）
          <textarea
            aria-label="面经原文"
            data-testid="import-notes-text"
            rows={5}
            maxLength={60000}
            value={pastedText}
            onChange={(event) => setPastedText(event.target.value)}
            placeholder="直接粘贴牛客 / 小红书 / 个人复盘面经题目，支持多题混合文本…"
          />
        </label>

        <QueryState error={action.error} errorDetail={action.errorDetail} />

        <div className="ial-actions">
          <button
            type="submit"
            className="ial-button ial-primary"
            data-testid="import-notes-submit"
            disabled={action.busy || !canSubmit}
          >
            {action.busy ? "提交中…" : "加入后台异步解析"}
          </button>
          <button type="button" className="ial-button" disabled={action.busy} onClick={onClose}>
            取消
          </button>
        </div>
      </form>
    </section>
  );
}

export default function InterviewNotes() {
  const [params, setParams] = useSearchParams();
  const taskCenter = useTaskCenter();

  const [query, setQuery] = useState("");
  const [actionFilter, setActionFilter] = useState("all");
  const [importOpen, setImportOpen] = useState(() => params.get("import") === "1");
  const [filteredOpen, setFilteredOpen] = useState(false);
  const [selectedSet, setSelectedSet] = useState<InterviewSet>();
  const [toast, setToast] = useState("");
  const [dismissedIds, setDismissedIds] = useState<Set<number>>(() => new Set());
  const [salvagedIds, setSalvagedIds] = useState<Set<number>>(() => new Set());

  const feedbackAction = useAction();
  const admitted = useRead<AdmittedCurationPayload>("/bank/curation/admitted");
  const filtered = useRead<FilteredCurationPayload>("/bank/curation/filtered");
  const sets = useRead<Items<InterviewSet>>("/bank/interview-sets");

  const showImportModal = importOpen || params.get("import") === "1";

  const admittedItems = (admitted.data?.items ?? []).filter(
    (item) =>
      !dismissedIds.has(item.trace_id) &&
      (actionFilter === "all" || item.ai_action === actionFilter) &&
      matches(
        query,
        item.title,
        item.topic,
        item.company,
        item.matched_project,
        item.ai_rationale,
      ),
  );

  const filteredItems = (filtered.data?.items ?? []).filter(
    (item) =>
      !salvagedIds.has(item.trace_id) && matches(query, item.title, item.ai_rationale, item.source_kind),
  );

  const interviewSets = (sets.data?.items ?? []).filter((item) =>
    matches(query, item.title, item.project_name),
  );

  function openImport() {
    setImportOpen(true);
    setSelectedSet(undefined);
  }

  function closeImport() {
    setImportOpen(false);
    if (params.has("import")) {
      const next = new URLSearchParams(params);
      next.delete("import");
      setParams(next, { replace: true });
    }
  }

  function handleImportSubmitted() {
    closeImport();
    setToast("已加入后台异步解析 · 进度实时同步至右上角任务与消息中心");
    void taskCenter.refresh();
  }

  function handleDismiss(item: AdmittedCurationItem) {
    void feedbackAction.run(async () => {
      await api.post(`/bank/curation/${item.trace_id}/feedback`, { action: "dismiss" });
      setDismissedIds((prev) => new Set(prev).add(item.trace_id));
      setToast("已标记「不适合我」(RL -1)，后续 AI 将降低同类题目的入库权重。");
      admitted.reload();
    });
  }

  function handleSalvage(item: FilteredCurationItem) {
    void feedbackAction.run(async () => {
      await api.post(`/bank/curation/${item.trace_id}/feedback`, { action: "salvage" });
      setSalvagedIds((prev) => new Set(prev).add(item.trace_id));
      setToast("已捞回入库 (RL +1)，题目已加入面经素材库并同步增强召回偏好。");
      admitted.reload();
      filtered.reload();
    });
  }

  return (
    <>
      <PageTitle
        title="面经素材库"
        intro="AI 自主筛选与项目定制改写高价值真题；不合适一键负反馈（RL -1），误杀随时在 30 天过滤池一键捞回（RL +1）。"
      >
        <button
          type="button"
          className="ial-button ial-primary"
          data-testid="open-async-import"
          onClick={openImport}
        >
          <Icon name="paperclip" />
          导入面经
        </button>
      </PageTitle>

      {toast && (
        <div className="cp-status-toast cp-status-toast-row" role="status" data-testid="curation-toast">
          <span>{toast}</span>
          <button
            type="button"
            className="ial-button"
            onClick={() => taskCenter.openDrawer("active")}
          >
            查看任务中心
          </button>
        </div>
      )}

      {showImportModal && (
        <AsyncImportModal onClose={closeImport} onSubmitted={handleImportSubmitted} />
      )}

      <section className="ial-panel">
        <div className="ial-toolbar">
          <Search value={query} onChange={setQuery} placeholder="搜索真题、公司、关联项目或 AI 理由" />
          <select
            aria-label="AI 入库方式筛选"
            value={actionFilter}
            onChange={(event) => setActionFilter(event.target.value)}
          >
            <option value="all">全部入库真题</option>
            <option value="ADAPT">ADAPT · 项目定制改写</option>
            <option value="ADMIT">ADMIT · 精准入库</option>
          </select>
          <span className="ial-spacer" />
          <small className="cp-tabular">
            {admitted.data ? `已入库 ${admittedItems.length} 题` : ""}
          </small>
        </div>

        <QueryState error={feedbackAction.error} errorDetail={feedbackAction.errorDetail} />
        <QueryState
          {...admitted}
          retry={admitted.reload}
          empty={
            admitted.data && !admittedItems.length && !interviewSets.length
              ? query || actionFilter !== "all"
                ? "没有符合筛选条件的入库面经。"
                : "暂无 AI 自主入库的面经真题。点击右上角「导入面经」提交文件、链接或文本即可后台异步解析。"
              : undefined
          }
        />

        {admittedItems.length > 0 && (
          <ul className="cp-curation-list">
            {admittedItems.map((item) => {
              const conf = formatConfidence(item.confidence);
              return (
                <li
                  key={item.trace_id}
                  className="cp-curation-card"
                  data-testid={`curation-admitted-${item.trace_id}`}
                >
                  <header className="cp-curation-head">
                    <div className="cp-curation-title-wrap">
                      <h3>{item.title}</h3>
                      <div className="cp-curation-meta">
                        {item.company && <span>{item.company}</span>}
                        {item.topic && <span>{item.topic}</span>}
                        {item.difficulty ? (
                          <span className="cp-tabular">难度 {item.difficulty} / 5</span>
                        ) : null}
                        {item.created_at ? (
                          <span className="cp-tabular">{dateText(item.created_at)}</span>
                        ) : null}
                      </div>
                    </div>
                  </header>

                  <div className="cp-curation-rationale" data-testid={`curation-rationale-${item.trace_id}`}>
                    <span
                      className={`cp-curation-badge ${
                        item.ai_action === "ADAPT" ? "is-adapt" : "is-admit"
                      }`}
                    >
                      🤖 AI 入库理由 · {actionLabel(item.ai_action)}
                      {conf ? ` · 置信度 ${conf}` : ""}
                    </span>
                    {item.matched_project && (
                      <span className="cp-curation-project-pill">
                        关联项目：{item.matched_project}
                      </span>
                    )}
                    {item.ai_rationale && <p>{item.ai_rationale}</p>}
                  </div>

                  {item.answer_markdown ? (
                    <details className="cp-curation-answer" open>
                      <summary>参考讲解与高分破题思路</summary>
                      <div className="cp-curation-answer-body">
                        <UnifiedProse text={item.answer_markdown} allowLinks={false} />
                      </div>
                    </details>
                  ) : null}

                  <div className="cp-curation-actions">
                    <ButtonLink to={chatLink("boost", item.title)} primary>
                      💬 带入聊天开练
                    </ButtonLink>
                    <button
                      type="button"
                      className="ial-button cp-rl-dismiss-btn"
                      data-testid={`curation-dismiss-${item.trace_id}`}
                      disabled={feedbackAction.busy}
                      onClick={() => handleDismiss(item)}
                    >
                      👎 不适合我 (RL -1)
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        {interviewSets.length > 0 && (
          <div className="cp-interview-sets-block">
            <h3 className="cp-subsection-title">已保存的项目面试题集</h3>
            <ul className="ial-list">
              {interviewSets.map((paper) => (
                <Row
                  icon="notes"
                  key={paper.id}
                  title={paper.title}
                  subtitle={paper.project_name}
                  status="面试题集"
                >
                  <ButtonLink
                    to={chatPromptLink(`/grill 用面经模式逐题拷打「${paper.title}」`, {
                      importId: paper.import_id,
                    })}
                    primary
                  >
                    🔥 /grill 刷这套面经
                  </ButtonLink>
                  <button
                    type="button"
                    className="ial-button"
                    onClick={() => setSelectedSet(paper)}
                  >
                    查看题集
                  </button>
                </Row>
              ))}
            </ul>
            {selectedSet && (
              <section className="ial-open" ref={reveal} aria-label="面试题集">
                <div className="ial-toolbar">
                  <h3>{selectedSet.title}</h3>
                  <span className="ial-spacer" />
                  <button
                    type="button"
                    className="ial-button"
                    onClick={() => setSelectedSet(undefined)}
                  >
                    关闭题集
                  </button>
                </div>
                <ol>
                  {selectedSet.questions?.map((question) => (
                    <li key={question.id ?? question.item_id}>{question.title}</li>
                  ))}
                </ol>
                <ButtonLink to={chatLink("digest", selectedSet.title)}>在聊天中消化考点</ButtonLink>
              </section>
            )}
          </div>
        )}
      </section>

      <section className="ial-panel cp-filtered-drawer" aria-label="AI 自动过滤池">
        <button
          type="button"
          className="cp-filtered-drawer-toggle"
          aria-expanded={filteredOpen}
          data-testid="curation-filtered-toggle"
          onClick={() => setFilteredOpen((open) => !open)}
        >
          <span className="cp-filtered-toggle-title">
            <strong>🗂️ AI 自动过滤池（近 30 天）</strong>
            <small>自动跳过重复题、寒暄或与目标岗位无关题目，支持随时一键捞回并纠偏 AI</small>
          </span>
          <span className="cp-filtered-count-pill cp-tabular">
            {filtered.data ? `${filteredItems.length} 题` : "—"} {filteredOpen ? "▴" : "▾"}
          </span>
        </button>

        {filteredOpen && (
          <div className="cp-filtered-drawer-body" data-testid="curation-filtered-list">
            <QueryState
              {...filtered}
              retry={filtered.reload}
              empty={
                filtered.data && !filteredItems.length
                  ? "近 30 天暂无被 AI 自动过滤的题目。"
                  : undefined
              }
            />
            {filteredItems.length > 0 && (
              <ul className="cp-filtered-list">
                {filteredItems.map((item) => (
                  <li
                    key={item.trace_id}
                    className="cp-filtered-row"
                    data-testid={`curation-filtered-${item.trace_id}`}
                  >
                    <div className="cp-filtered-row-main">
                      <strong>{item.title || "未命名题目"}</strong>
                      <p className="cp-filtered-reason">
                        跳过理由：{item.ai_rationale || "与当前目标岗位关联度较低或已存在相似题"}
                      </p>
                      <small className="cp-tabular">
                        {[
                          item.source_kind ? `来源 ${item.source_kind}` : "",
                          formatConfidence(item.confidence)
                            ? `置信度 ${formatConfidence(item.confidence)}`
                            : "",
                          dateText(item.created_at),
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </small>
                    </div>
                    <button
                      type="button"
                      className="ial-button ial-primary"
                      data-testid={`curation-salvage-${item.trace_id}`}
                      disabled={feedbackAction.busy}
                      onClick={() => handleSalvage(item)}
                    >
                      捞回入库 (RL +1)
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>
    </>
  );
}

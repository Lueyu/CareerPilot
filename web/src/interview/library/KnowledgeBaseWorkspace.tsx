import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  knowledgeApi,
  type KnowledgeDocumentDetail,
  type KnowledgeDocumentItem,
} from '../../api/knowledge';
import StudyMarkdown from '../../components/StudyMarkdown';
import { useWorkspaceSession } from '../../components/WorkspaceLogin';
import DeveloperRagDrawer from './DeveloperRagDrawer';
import { ButtonLink, chatLink } from './ui';
import './knowledge.css';

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function friendlyStatus(doc: KnowledgeDocumentItem): { label: string; cls: string } {
  switch (doc.status) {
    case 'READY':
      return { label: '准备就绪 · 可在对话中直接提问', cls: 'is-ready' };
    case 'PARSING':
      return { label: '正在整理文档版面…', cls: 'is-busy' };
    case 'INDEXING':
      return { label: '正在建立智能检索…', cls: 'is-busy' };
    case 'UPLOADED':
      return { label: '已排队等待处理…', cls: 'is-busy' };
    case 'FAILED':
      return { label: doc.error_message || '处理未完成，请重试', cls: 'is-failed' };
    default:
      return { label: doc.status, cls: 'is-busy' };
  }
}

export default function KnowledgeBaseWorkspace() {
  const { isDeveloper } = useWorkspaceSession();
  const [searchParams, setSearchParams] = useSearchParams();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [docs, setDocs] = useState<KnowledgeDocumentItem[]>([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<number | null>(() => {
    const fromUrl = Number(searchParams.get('doc') || '');
    return Number.isInteger(fromUrl) && fromUrl > 0 ? fromUrl : null;
  });
  const [detail, setDetail] = useState<KnowledgeDocumentDetail | null>(null);
  const [lensOpen, setLensOpen] = useState(false);

  const loadList = useCallback(async () => {
    try {
      const res = await knowledgeApi.listDocuments({ q: query });
      setDocs(res.items);
      setErr(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  // Auto-poll while any document is actively parsing or indexing
  const hasInFlight = docs.some((d) =>
    ['UPLOADED', 'PARSING', 'INDEXING'].includes(d.status),
  );
  useEffect(() => {
    if (!hasInFlight) return;
    const id = window.setInterval(() => {
      void loadList();
    }, 2500);
    return () => window.clearInterval(id);
  }, [hasInFlight, loadList]);

  useEffect(() => {
    if (selectedId == null) {
      setDetail(null);
      setLensOpen(false);
      return;
    }
    let cancelled = false;
    void knowledgeApi
      .getDocument(selectedId)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch((e) => {
        if (!cancelled) setErr(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  async function handleFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0 || uploading) return;
    setUploading(true);
    setErr(null);
    try {
      await knowledgeApi.uploadDocuments(Array.from(fileList));
      await loadList();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  function openReader(id: number) {
    setSelectedId(id);
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set('doc', String(id));
      return next;
    });
  }

  function closeReader() {
    setSelectedId(null);
    setDetail(null);
    setLensOpen(false);
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.delete('doc');
      return next;
    });
  }

  return (
    <section className="ial-panel" aria-label="多格式个人知识库" style={{ marginBottom: 18 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
        <div>
          <h2 style={{ margin: '0 0 4px', fontSize: 16 }}>多格式参考资料库</h2>
          <p style={{ margin: 0, fontSize: 12.5, opacity: 0.76 }}>
            导入技术书籍、面经文档、架构讲义或源码文件，在对话中随时提问并定位原文出处。
          </p>
        </div>
        <input
          type="search"
          aria-label="搜索知识库文档"
          placeholder="搜索已导入文档…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ padding: '7px 12px', borderRadius: 10, border: '1px solid var(--cp-border-default, #d7d5ce)', fontSize: 13 }}
        />
      </div>

      <div
        className={`cp-kb-dropzone${dragging ? ' is-dragging' : ''}`}
        onClick={() => fileInputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          void handleFiles(e.dataTransfer.files);
        }}
      >
        <input
          ref={fileInputRef}
          type="file"
          multiple
          hidden
          accept=".pdf,.pptx,.docx,.xlsx,.xls,.csv,.tsv,.md,.markdown,.txt,.html,.htm,.epub,.ipynb,.py,.ts,.tsx,.js,.go,.java,.rs,.sql,.json,.yaml,.yml,.png,.jpg,.jpeg,.webp,.zip"
          onChange={(e) => void handleFiles(e.target.files)}
        />
        <p className="cp-kb-dropzone-title">
          {uploading ? '正在上传并准备解析…' : '拖拽文件到此处，或点击选择资料导入（单文件最高 50 MB）'}
        </p>
        <p className="cp-kb-dropzone-sub">自动保留章节标题、跨页数据表格与幻灯片演讲者备注</p>
        <div className="cp-kb-format-pills" aria-hidden="true">
          {['PDF', 'PPTX', 'DOCX', 'XLSX / CSV', 'Markdown / HTML', 'EPUB / Notebook', '源码文件', '图片扫描件', 'ZIP'].map((fmt) => (
            <span key={fmt} className="cp-kb-format-pill">
              {fmt}
            </span>
          ))}
        </div>
      </div>

      {err && (
        <p role="alert" style={{ color: '#b91c1c', fontSize: 12.5, marginTop: 10 }}>
          {err}
        </p>
      )}

      {!loading && docs.length > 0 && selectedId == null && (
        <div className="cp-kb-doc-list">
          {docs.map((doc) => {
            const st = friendlyStatus(doc);
            return (
              <div key={doc.id} className="cp-kb-doc-row">
                <div className="cp-kb-doc-main">
                  <div className="cp-kb-doc-title-row">
                    <span className="cp-kb-format-pill">{doc.format_label}</span>
                    <span className="cp-kb-doc-title">{doc.title}</span>
                    <span className={`cp-kb-status-pill ${st.cls}`}>{st.label}</span>
                  </div>
                  <div className="cp-kb-doc-meta">
                    <span>{doc.file_name}</span>
                    <span>· {formatBytes(doc.file_size_bytes)}</span>
                    {doc.page_count > 1 && <span>· 共 {doc.page_count} 页/节</span>}
                    {isDeveloper && doc._debug && (
                      <span className="cp-kb-dev-telemetry-strip">
                        {`Parent ${doc._debug.parent_chunk_count} · Child ${doc._debug.child_chunk_count} · ${doc._debug.active_embedding_model || 'pending'}`}
                      </span>
                    )}
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                  {doc.status === 'READY' && (
                    <button
                      type="button"
                      data-testid={`kb-open-doc-${doc.id}`}
                      className="ial-button"
                      onClick={() => openReader(doc.id)}
                    >
                      阅读全文
                    </button>
                  )}
                  {doc.status === 'FAILED' && (
                    <button
                      type="button"
                      className="ial-button"
                      onClick={() => void knowledgeApi.retryDocument(doc.id).then(loadList).catch((e) => setErr(String(e)))}
                    >
                      重试
                    </button>
                  )}
                  <button
                    type="button"
                    className="ial-button"
                    onClick={() => void knowledgeApi.deleteDocument(doc.id).then(loadList)}
                  >
                    移除
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {selectedId != null && detail && (
        <div className={`cp-kb-reader-shell${isDeveloper && lensOpen ? ' has-dev-drawer' : ''}`}>
          <div className="cp-kb-reader-card">
            <div className="cp-kb-reader-head">
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <button type="button" className="ial-button" onClick={closeReader}>
                    ← 返回资料列表
                  </button>
                  <span className="cp-kb-format-pill">{detail.format_label}</span>
                  <strong style={{ fontSize: 16 }}>{detail.title}</strong>
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <ButtonLink to={chatLink('review', `结合知识库里的《${detail.title}》讲解重点`)} primary>
                  围绕本文提问 →
                </ButtonLink>
                {isDeveloper && (
                  <button
                    type="button"
                    data-testid="toggle-developer-lens"
                    className="cp-kb-lens-btn"
                    onClick={() => setLensOpen((v) => !v)}
                  >
                    🛠️ {lensOpen ? '收起透视台' : '开发者工程透视台'}
                  </button>
                )}
              </div>
            </div>

            {detail.outline.length > 0 && (
              <div className="cp-kb-outline-bar" aria-label="文档章节目录">
                {detail.outline.slice(0, 14).map((sec) => (
                  <span key={sec.id} className="cp-kb-outline-chip">
                    {sec.title}
                    {sec.locator_label ? ` (${sec.locator_label})` : ''}
                  </span>
                ))}
              </div>
            )}

            <div className="ia-chat-prose">
              <StudyMarkdown text={detail.clean_markdown || '暂无正文内容。'} allowLinks={false} />
            </div>
          </div>

          {isDeveloper && lensOpen && (
            <DeveloperRagDrawer documentId={detail.id} onClose={() => setLensOpen(false)} />
          )}
        </div>
      )}
    </section>
  );
}

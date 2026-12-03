import { Link } from 'react-router-dom';
import type { ChatSource } from '../chat/model';
import './knowledge.css';

interface ParsedCitationPayload {
  title: string;
  fileName: string;
  suffix: string;
  locator: string;
  section: string;
  excerpt: string;
  debug?: {
    ce_score?: number;
    rrf_rank?: number;
    bm25_score?: number;
    dense_sim?: number;
    parent_indices?: number[];
  };
}

function parseSourcePayload(source: ChatSource): ParsedCitationPayload {
  try {
    const raw = JSON.parse(source.text || '{}') as Record<string, unknown>;
    return {
      title: String(raw['文档'] || raw['笔记'] || raw['题目'] || source.label || '参考资料'),
      fileName: String(raw['文件名'] || ''),
      suffix: String(raw['格式'] || ''),
      locator: String(raw['位置'] || ''),
      section: String(raw['章节'] || ''),
      excerpt: String(raw['摘录'] || ''),
      debug:
        raw._debug && typeof raw._debug === 'object'
          ? (raw._debug as ParsedCitationPayload['debug'])
          : undefined,
    };
  } catch {
    return {
      title: source.label || '参考资料',
      fileName: '',
      suffix: '',
      locator: '',
      section: '',
      excerpt: source.text || '',
    };
  }
}

export function KnowledgeCitationCard({
  source,
  isDeveloper = false,
}: {
  source: ChatSource;
  isDeveloper?: boolean;
}) {
  const parsed = parseSourcePayload(source);
  const metaParts = [parsed.locator, parsed.section].filter(Boolean);

  return (
    <div className="cp-kb-citation-card">
      <div className="cp-kb-citation-top">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {parsed.suffix && <span className="cp-kb-format-pill">{parsed.suffix.replace('.', '').toUpperCase()}</span>}
          <strong style={{ fontSize: 13 }}>{parsed.title}</strong>
          {metaParts.length > 0 && (
            <span style={{ fontSize: 12, opacity: 0.72 }}>{metaParts.join(' · ')}</span>
          )}
        </div>
        {source.kind === 'knowledge_doc' && source.id ? (
          <Link
            to={`/library/materials?doc=${encodeURIComponent(String(source.id))}`}
            style={{ fontSize: 12, fontWeight: 600 }}
          >
            查看原文 →
          </Link>
        ) : null}
      </div>

      {parsed.excerpt && (
        <p className="cp-kb-citation-excerpt">
          {parsed.excerpt.length > 220 ? `${parsed.excerpt.slice(0, 220)}…` : parsed.excerpt}
        </p>
      )}

      {isDeveloper && parsed.debug && (
        <div className="cp-kb-dev-telemetry-strip">
          <span>CE {Number(parsed.debug.ce_score ?? 0).toFixed(4)}</span>
          {parsed.debug.rrf_rank != null && <span>· RRF #{parsed.debug.rrf_rank}</span>}
          <span>· BM25 {Number(parsed.debug.bm25_score ?? 0).toFixed(2)}</span>
          <span>· Cos {Number(parsed.debug.dense_sim ?? 0).toFixed(3)}</span>
          {parsed.debug.parent_indices?.length ? (
            <span>· Parent #{parsed.debug.parent_indices.join(',')}</span>
          ) : null}
        </div>
      )}
    </div>
  );
}

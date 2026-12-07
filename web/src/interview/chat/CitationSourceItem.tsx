import { useLocale } from "../../i18n";
import { KnowledgeCitationCard } from "../library/KnowledgeCitationCard";
import { parseCitationSource, type ChatSource } from "./model";

export interface CitationSourceItemProps {
  source: ChatSource;
  isDeveloper?: boolean;
}

export function CitationSourceItem({ source, isDeveloper = false }: CitationSourceItemProps) {
  const english = useLocale() === "en";

  if (source.kind === "knowledge_doc" || source.kind === "library_note") {
    return <KnowledgeCitationCard source={source} isDeveloper={isDeveloper} />;
  }

  const parsed = parseCitationSource(source, english);
  const isMemory = parsed.kind === "user_memory" || parsed.kind === "project_memory";
  const isUntrustedExternal = Boolean(
    source.untrusted ||
      source.source_authority === "UNTRUSTED_SOURCE_V1" ||
      source.kind === "inline_url_context" ||
      source.provenance === "inline_url",
  );

  return (
    <div className="cp-citation-item" data-citation-kind={parsed.kind}>
      <div className="cp-citation-head">
        <span className={`cp-citation-badge${isMemory ? " is-memory" : ""}`}>
          {parsed.categoryLabel}
        </span>
        {parsed.title && parsed.title !== parsed.categoryLabel && !parsed.categoryLabel.endsWith(parsed.title) && (
          <strong className="cp-citation-title">{parsed.title}</strong>
        )}
        {isUntrustedExternal && (
          <small className="ia-inspector-chip" data-testid="untrusted-external-source-badge">
            {english ? "External Web · Unverified" : "外部网页·未验证"}
          </small>
        )}
        {parsed.provenanceLabel && (
          <span className="cp-citation-provenance">{parsed.provenanceLabel}</span>
        )}
      </div>
      {parsed.body && <p className="cp-citation-body">{parsed.body}</p>}
      {parsed.metaTags.length > 0 && (
        <div className="cp-citation-tags">
          {parsed.metaTags.map((tag) => (
            <span key={`${tag.label}:${tag.value}`} className="cp-citation-tag">
              <em>{tag.label}</em>
              <span>{tag.value}</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

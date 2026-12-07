import { useState } from "react";
import { BookOpen, ChevronDown } from "lucide-react";
import { useLocale } from "../../i18n";
import { UnifiedProse } from "../kit/UnifiedProse";
import { KnowledgeCitationCard } from "../library/KnowledgeCitationCard";
import { formatSourcePreviewText, type ChatSource, type Message } from "./model";

export interface InlineReferenceCardProps {
  message: Message;
  isDeveloper?: boolean;
  defaultOpen?: boolean;
}

function cleanMessageProse(content: string): string {
  return content.split(/(?:^|\n)```study-blocks\s*(?:\n|$)/, 1)[0].trim();
}

export function isQuestionLinkedReply(message: Message, pairedUser?: Message): boolean {
  if (message.status !== "completed") return false;
  if (message.agent_question_id || message.question_id) return true;
  if (message.exam_review) return true;
  if (pairedUser?.agent_question_id || pairedUser?.question_id) return true;
  const hasRefSources = Boolean(
    message.sources?.some((s) =>
      ["question", "bank_question", "rubric", "reference", "knowledge_doc", "library_note"].includes(
        String(s.kind || "").toLowerCase(),
      ),
    ),
  );
  if (hasRefSources) return true;
  if (
    (message.action === "critique" || message.action === "interview") &&
    Boolean(message.sources?.length)
  ) {
    return true;
  }
  if (pairedUser && /题目：|参考解析|评分要点|评分标准/i.test(pairedUser.content)) {
    return true;
  }
  return false;
}

export function InlineReferenceCard({
  message,
  isDeveloper = false,
  defaultOpen = false,
}: InlineReferenceCardProps) {
  const english = useLocale() === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const [expanded, setExpanded] = useState(defaultOpen);

  const sources: ChatSource[] = (message.sources ?? []).filter(
    (s) => s.kind !== "library_summary",
  );
  const prose = cleanMessageProse(message.content);
  const rubricSources = sources.filter((s) => Boolean(s.text));

  if (!prose && sources.length === 0) return null;

  return (
    <section
      className={`cp-inline-ref-card${expanded ? " is-open" : ""}`}
      data-testid="inline-reference-card"
      data-message-id={message.id}
    >
      <button
        type="button"
        className="cp-inline-ref-toggle"
        data-testid={`inline-reference-toggle-${message.id}`}
        aria-expanded={expanded}
        onClick={() => setExpanded((cur) => !cur)}
      >
        <span className="cp-inline-ref-toggle-left">
          <BookOpen size={14} aria-hidden="true" />
          <span>{label("📖 参考解析与评分要点", "📖 Reference Explanation & Rubric Points")}</span>
          {sources.length > 0 && (
            <small className="cp-inline-ref-count cp-tabular">
              {label(`${sources.length} 条依据`, `${sources.length} refs`)}
            </small>
          )}
        </span>
        <ChevronDown
          size={14}
          className={`cp-inline-ref-caret${expanded ? " is-open" : ""}`}
          aria-hidden="true"
        />
      </button>

      {expanded && (
        <div className="cp-inline-ref-body" data-testid={`inline-reference-body-${message.id}`}>
          {rubricSources.length > 0 ? (
            <ul className="cp-inline-ref-sources">
              {sources.map((source, idx) => (
                <li key={`${source.kind}:${source.id}:${idx}`} className="cp-inline-ref-source-item">
                  {source.kind === "knowledge_doc" || source.kind === "library_note" ? (
                    <KnowledgeCitationCard source={source} isDeveloper={isDeveloper} />
                  ) : (
                    <>
                      <div className="cp-inline-ref-source-head">
                        <strong>{source.label}</strong>
                        {(source.untrusted ||
                          source.source_authority === "UNTRUSTED_SOURCE_V1" ||
                          source.kind === "inline_url_context" ||
                          source.provenance === "inline_url") && (
                          <small
                            className="ia-inspector-chip"
                            data-testid="untrusted-external-source-badge"
                          >
                            {label("外部网页·未验证", "External Web · Unverified")}
                          </small>
                        )}
                        {isDeveloper && source.provenance && (
                          <small className="ia-inspector-chip">{source.provenance}</small>
                        )}
                      </div>
                      {source.text && (
                        <UnifiedProse text={formatSourcePreviewText(source.text)} allowLinks={false} />
                      )}
                    </>
                  )}
                </li>
              ))}
            </ul>
          ) : prose ? (
            <div className="cp-inline-ref-prose">
              <UnifiedProse text={prose} allowLinks={false} />
            </div>
          ) : null}

          {rubricSources.length > 0 && prose && (
            <details className="cp-inline-ref-full-answer">
              <summary>{label("展开本轮完整作答解析", "Show full turn explanation")}</summary>
              <UnifiedProse text={prose} allowLinks={false} />
            </details>
          )}
        </div>
      )}
    </section>
  );
}

export default InlineReferenceCard;

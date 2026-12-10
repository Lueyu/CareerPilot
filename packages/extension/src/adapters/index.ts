export type SupportedProvider = "linkedin" | "zhipin" | "liepin" | "maimai" | "generic";

export type SectionKind = "experience" | "jd" | "education" | "skills" | "summary" | "other";

export interface ExtractedSection {
  heading: string;
  content: string;
  kind: SectionKind;
}

export interface PageExtractionPayload {
  url: string;
  title: string;
  text: string;
  sections: ExtractedSection[];
  provider_hint: SupportedProvider;
}

export interface AdapterRule {
  selector: string;
  kind: SectionKind;
  headingHint?: string;
}

export interface DocElementLike {
  innerText?: string;
  textContent?: string | null;
  querySelector?: (selector: string) => DocElementLike | null;
}

export interface DocumentLike {
  title?: string;
  body?: DocElementLike | null;
  documentElement?: DocElementLike | null;
  querySelectorAll?: (selector: string) => Iterable<DocElementLike>;
}

const MAX_TEXT_CHARS = 180_000;
const MAX_SECTIONS = 40;

export const ADAPTER_SELECTORS: Record<SupportedProvider, AdapterRule[]> = {
  linkedin: [
    { selector: "section.artdeco-card, .experience-item, .pvs-list__outer-container, .pv-profile-section", kind: "experience" },
    { selector: ".jobs-description__content, .jobs-box__html-content, .show-more-less-html__markup", kind: "jd" },
    { selector: "main", kind: "summary" },
  ],
  zhipin: [
    { selector: ".job-detail-section, .job-sec-text, .detail-content", kind: "jd" },
    { selector: ".resume-item, .work-exp-box, .history-item, .project-exp-box", kind: "experience" },
    { selector: ".resume-detail, main", kind: "summary" },
  ],
  liepin: [
    { selector: ".job-intro-container, .job-detail-company, .paragraph-box", kind: "jd" },
    { selector: ".resume-section, .work-experience, .project-experience", kind: "experience" },
    { selector: "main", kind: "summary" },
  ],
  maimai: [
    { selector: ".work-exp, .profile-section, .resume-card, .contact-card", kind: "experience" },
    { selector: ".feed-card, .job-detail, main", kind: "summary" },
  ],
  generic: [
    { selector: "article, main, section", kind: "summary" },
  ],
};

function hostMatches(host: string, suffix: string): boolean {
  return host === suffix || host.endsWith(`.${suffix}`);
}

export function detectProviderHint(url: string): SupportedProvider {
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.toLowerCase();
    if (hostMatches(host, "linkedin.com") || hostMatches(host, "lnkd.in")) return "linkedin";
    if (hostMatches(host, "zhipin.com")) return "zhipin";
    if (hostMatches(host, "liepin.com")) return "liepin";
    if (hostMatches(host, "maimai.cn")) return "maimai";
  } catch {
    /* ignore invalid URL */
  }
  return "generic";
}

function readElText(el: DocElementLike | null | undefined): string {
  if (!el) return "";
  const raw = typeof el.innerText === "string" ? el.innerText : typeof el.textContent === "string" ? el.textContent : "";
  return raw.replace(/\r\n/g, "\n").trim();
}

export function extractPageWithAdapter(doc: DocumentLike, url: string): PageExtractionPayload {
  const provider_hint = detectProviderHint(url);
  const rules = ADAPTER_SELECTORS[provider_hint] || ADAPTER_SELECTORS.generic;
  const title = String(doc?.title || "").trim().slice(0, 500);
  const bodyText = readElText(doc?.body) || readElText(doc?.documentElement);
  const sections: ExtractedSection[] = [];
  const seenBlocks = new Set<string>();

  if (typeof doc?.querySelectorAll === "function") {
    for (const rule of rules) {
      let matched: Iterable<DocElementLike> = [];
      try {
        matched = doc.querySelectorAll(rule.selector);
      } catch {
        matched = [];
      }
      for (const node of matched) {
        const content = readElText(node);
        if (!content || content.length < 12) continue;
        const normKey = content.slice(0, 200).replace(/\s+/g, " ").toLowerCase();
        if (seenBlocks.has(normKey)) continue;
        seenBlocks.add(normKey);

        const headingNode = typeof node.querySelector === "function" ? node.querySelector("h1, h2, h3, h4, .title") : null;
        const firstLine = content.split("\n")[0]?.trim() || "";
        const heading = (readElText(headingNode) || rule.headingHint || firstLine).slice(0, 120);
        sections.push({
          heading,
          content: content.slice(0, 12_000),
          kind: rule.kind,
        });
        if (sections.length >= MAX_SECTIONS) break;
      }
      if (sections.length >= MAX_SECTIONS) break;
    }
  }

  return {
    url,
    title,
    text: bodyText.slice(0, MAX_TEXT_CHARS),
    sections,
    provider_hint,
  };
}

/**
 * Self-contained DOM extractor executed in the target tab's isolated world via `chrome.scripting.executeScript`.
 * Must NOT reference module-level variables so Chrome serialization preserves behavior.
 */
export function extractPageInPageContext(
  targetUrl: string,
  selectorMap: Record<string, AdapterRule[]>,
): PageExtractionPayload {
  const d = (globalThis as unknown as { document?: DocumentLike }).document;
  const host = (() => {
    try {
      return new URL(targetUrl).hostname.toLowerCase();
    } catch {
      return "";
    }
  })();
  let provider: SupportedProvider = "generic";
  if (host === "linkedin.com" || host.endsWith(".linkedin.com") || host === "lnkd.in") provider = "linkedin";
  else if (host === "zhipin.com" || host.endsWith(".zhipin.com")) provider = "zhipin";
  else if (host === "liepin.com" || host.endsWith(".liepin.com")) provider = "liepin";
  else if (host === "maimai.cn" || host.endsWith(".maimai.cn")) provider = "maimai";

  const rules = selectorMap[provider] || selectorMap.generic || [];
  const title = String(d?.title || "").trim().slice(0, 500);
  const bodyEl = d?.body || d?.documentElement;
  const bodyRaw = typeof bodyEl?.innerText === "string" ? bodyEl.innerText : String(bodyEl?.textContent || "");
  const text = bodyRaw.replace(/\r\n/g, "\n").trim().slice(0, 180_000);

  const sections: ExtractedSection[] = [];
  const seen = new Set<string>();
  if (typeof d?.querySelectorAll === "function") {
    for (const rule of rules) {
      let list: Iterable<DocElementLike> = [];
      try {
        list = d.querySelectorAll(rule.selector);
      } catch {
        list = [];
      }
      for (const el of list) {
        const raw = typeof el.innerText === "string" ? el.innerText : String(el.textContent || "");
        const content = raw.replace(/\r\n/g, "\n").trim();
        if (!content || content.length < 12) continue;
        const key = content.slice(0, 200).replace(/\s+/g, " ").toLowerCase();
        if (seen.has(key)) continue;
        seen.add(key);
        const hNode = typeof el.querySelector === "function" ? el.querySelector("h1, h2, h3, h4, .title") : null;
        const hText = hNode ? String(hNode.innerText || hNode.textContent || "").trim() : "";
        const firstLine = content.split("\n")[0]?.trim() || "";
        sections.push({
          heading: (hText || rule.headingHint || firstLine).slice(0, 120),
          content: content.slice(0, 12_000),
          kind: rule.kind,
        });
        if (sections.length >= 40) break;
      }
      if (sections.length >= 40) break;
    }
  }

  return {
    url: targetUrl,
    title,
    text,
    sections,
    provider_hint: provider,
  };
}

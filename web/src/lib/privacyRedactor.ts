export interface RedactionRule {
  id?: string;
  find: string;
  replace: string;
  caseSensitive?: boolean;
}

export interface RedactionRuleMatch {
  find: string;
  replace: string;
  count: number;
}

export interface RedactionResult {
  redactedText: string;
  totalReplacements: number;
  matches: RedactionRuleMatch[];
}

export interface NdaRulePreset {
  id: string;
  labelZh: string;
  labelEn: string;
  find: string;
  replace: string;
}

export const DEFAULT_NDA_RULE_PRESETS: ReadonlyArray<NdaRulePreset> = [
  {
    id: 'client_name',
    labelZh: '+ 客户名称 → 某头部消费品客户A',
    labelEn: '+ Client Name → Client A',
    find: '真实客户名',
    replace: '某头部消费品客户A',
  },
  {
    id: 'amount',
    labelZh: '+ 保密金额 → XX亿',
    labelEn: '+ Undisclosed Revenue → XX B',
    find: '具体金额',
    replace: 'XX亿',
  },
  {
    id: 'ma_target',
    labelZh: '+ 并购标的 → 标的Project Alpha',
    labelEn: '+ M&A Target → Project Alpha',
    find: '并购标的名称',
    replace: '标的Project Alpha',
  },
  {
    id: 'margin',
    labelZh: '+ 保密毛利率 → XX%',
    labelEn: '+ Margin → XX%',
    find: '内部毛利率',
    replace: 'XX%',
  },
];

function escapeRegExp(literal: string): string {
  return literal.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function normalizeRedactionRules(
  rules: ReadonlyArray<RedactionRule> | null | undefined,
): Array<{ find: string; replace: string; caseSensitive: boolean }> {
  if (!Array.isArray(rules) || rules.length === 0) return [];
  const byKey = new Map<string, { find: string; replace: string; caseSensitive: boolean }>();
  for (const item of rules) {
    if (!item || typeof item.find !== 'string' || typeof item.replace !== 'string') continue;
    const find = item.find.trim();
    if (!find) continue;
    const caseSensitive = Boolean(item.caseSensitive);
    const key = caseSensitive ? `cs:${find}` : `ci:${find.toLowerCase()}`;
    byKey.set(key, { find, replace: item.replace, caseSensitive });
  }
  return Array.from(byKey.values()).sort((a, b) => b.find.length - a.find.length);
}

export function applyRedactionRules(
  text: string,
  rules: ReadonlyArray<RedactionRule> | null | undefined,
): RedactionResult {
  const ordered = normalizeRedactionRules(rules);
  if (!text || ordered.length === 0) {
    return {
      redactedText: text,
      totalReplacements: 0,
      matches: ordered.map((r) => ({ find: r.find, replace: r.replace, count: 0 })),
    };
  }

  const counts = new Map<string, number>();
  for (const r of ordered) {
    counts.set(r.find, 0);
  }

  if (ordered.every((r) => !r.caseSensitive)) {
    const lookup = new Map<string, { find: string; replace: string }>();
    for (const r of ordered) {
      lookup.set(r.find.toLowerCase(), { find: r.find, replace: r.replace });
    }
    const combined = new RegExp(ordered.map((r) => escapeRegExp(r.find)).join('|'), 'gi');
    const redactedText = text.replace(combined, (matched) => {
      const hit = lookup.get(matched.toLowerCase());
      if (!hit) return matched;
      counts.set(hit.find, (counts.get(hit.find) ?? 0) + 1);
      return hit.replace;
    });
    const matches = ordered.map((r) => ({
      find: r.find,
      replace: r.replace,
      count: counts.get(r.find) ?? 0,
    }));
    return {
      redactedText,
      totalReplacements: matches.reduce((sum, m) => sum + m.count, 0),
      matches,
    };
  }

  let current = text;
  for (const r of ordered) {
    const re = new RegExp(escapeRegExp(r.find), r.caseSensitive ? 'g' : 'gi');
    current = current.replace(re, () => {
      counts.set(r.find, (counts.get(r.find) ?? 0) + 1);
      return r.replace;
    });
  }
  const matches = ordered.map((r) => ({
    find: r.find,
    replace: r.replace,
    count: counts.get(r.find) ?? 0,
  }));
  return {
    redactedText: current,
    totalReplacements: matches.reduce((sum, m) => sum + m.count, 0),
    matches,
  };
}

export function suggestNdaPatterns(text: string): RedactionRule[] {
  if (!text || !text.trim()) return [];
  const suggestions: RedactionRule[] = [];
  const seen = new Set<string>();
  const add = (find: string, replace: string) => {
    const trimmed = find.trim();
    const key = trimmed.toLowerCase();
    if (!trimmed || seen.has(key)) return;
    seen.add(key);
    suggestions.push({ find: trimmed, replace });
  };

  const orgRe = /([\u4e00-\u9fa5A-Za-z0-9]{2,16}(?:股份有限公司|有限责任公司|集团|控股|科技有限公司))/g;
  for (const m of text.matchAll(orgRe)) {
    add(m[1], '某客户企业A');
  }

  const amountRe = /((?:RMB|USD|CNY|\$|¥|￥)?\s*\d+(?:[.,]\d+)?\s*(?:亿元|亿美元|万元|亿元人民币))/gi;
  for (const m of text.matchAll(amountRe)) {
    add(m[1], 'XX亿元');
  }

  const projectRe = /((?:Project|标的)\s*[A-Za-z\u4e00-\u9fa5][A-Za-z0-9\u4e00-\u9fa5_-]{1,20})/g;
  for (const m of text.matchAll(projectRe)) {
    add(m[1], '标的Project Alpha');
  }

  return suggestions.slice(0, 8);
}

export function serializeRedactionMap(rules: ReadonlyArray<RedactionRule>): string {
  const ordered = normalizeRedactionRules(rules);
  return JSON.stringify(
    ordered.map((r) =>
      r.caseSensitive
        ? { find: r.find, replace: r.replace, case_sensitive: true }
        : { find: r.find, replace: r.replace },
    ),
  );
}

export function isBinaryOfficeOrPdfFile(file: { name: string }): boolean {
  return /\.(pptx|ppt|pdf|docx|doc)$/i.test(file.name);
}

export function isPlainTextUploadFile(file: { name: string; type?: string }): boolean {
  if (file.type && /^text\//i.test(file.type)) return true;
  return /\.(txt|md|markdown|csv|tsv|json|html|htm)$/i.test(file.name);
}

export function buildRedactedTextFile(originalFile: File, redactedText: string): File {
  try {
    return new File([redactedText], originalFile.name, {
      type: originalFile.type || 'text/plain;charset=utf-8',
    });
  } catch {
    return originalFile;
  }
}

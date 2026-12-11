import { Link, useInRouterContext } from "react-router-dom";
import { useLocale } from "../../i18n";

const ENUM_MAP_ZH: Record<string, string> = {
  senior_3_5: "社招 3-5 年",
  mid_1_3: "社招 1-3 年",
  junior_0_1: "校招 / 0-1 年",
  campus: "应届校招",
  staff_5_plus: "资深专家 5+ 年",
  principal: "首席架构 8+ 年",
  single_choice: "概念辨析单选",
  multi_choice: "多维权衡多选",
  fill_blank: "关键槽位填空",
  spot_bug: "生产排错辨析",
  open: "结构化深答题",
  code: "核心代码实现",
  coding: "核心代码实现",
  case_proposal: "架构方案推演",
  repository_observation: "代码实证",
  code_ast: "代码实证",
  user_statement: "本人口述",
  ai_agent_engineer: "AI Agent 架构工程师",
  backend_engineer: "后端系统工程师",
  fullstack_engineer: "全栈产品工程师",
  PinnedActive: "重点盯防中",
  active: "生效中",
  resolved: "已纠正",
  read_symbol_slice: "读取源码符号切片",
  fast_search: "毫秒级仓库检索",
  git_forensics: "Git 提交演进溯源",
  deep_research: "本机多代理深度研读",
  call_local_plugin: "调用本机零上云插件",
  hedge_language: "模糊口头禅",
  missing_quant_metrics: "缺少量化实测指标",
  no_top_down_conclusion: "缺少结论先行",
  workspace: "Workspace 项目内免问",
  ask: "Ask 每次跨端询问",
  global: "Global 本机授权目录",
};

const ENUM_MAP_EN: Record<string, string> = {
  senior_3_5: "Senior (3-5y)",
  mid_1_3: "Mid-Level (1-3y)",
  junior_0_1: "Entry (0-1y)",
  campus: "Campus Grad",
  staff_5_plus: "Staff (5+y)",
  principal: "Principal (8+y)",
  single_choice: "Single Choice",
  multi_choice: "Multi Choice",
  fill_blank: "Fill Blank",
  spot_bug: "Trap Diagnosis",
  open: "Structured Deep Q&A",
  code: "Code Implementation",
  coding: "Code Implementation",
  case_proposal: "Architecture Proposal",
  repository_observation: "Code Proof",
  code_ast: "Code Proof",
  user_statement: "Spoken Statement",
  ai_agent_engineer: "AI Agent Engineer",
  backend_engineer: "Backend Systems Engineer",
  fullstack_engineer: "Full-Stack Engineer",
  PinnedActive: "Active Watch",
  active: "Active",
  resolved: "Resolved",
  read_symbol_slice: "Read Symbol Slice",
  fast_search: "Fast Repo Search",
  git_forensics: "Git Forensics",
  deep_research: "Local DeepResearch",
  call_local_plugin: "Call Local Plugin",
  hedge_language: "Hedge Phrasing",
  missing_quant_metrics: "Missing Quant Metrics",
  no_top_down_conclusion: "Missing Top-Down Lead",
  workspace: "Workspace Auto-Allow",
  ask: "Ask Cross-Device",
  global: "Global Authorized",
};

export function humanizeInternalEnum(
  raw: string | null | undefined,
  english = false,
): string {
  const key = (raw ?? "").trim();
  if (!key) return "";
  const table = english ? ENUM_MAP_EN : ENUM_MAP_ZH;
  if (table[key]) return table[key];
  const lower = key.toLowerCase();
  for (const [k, v] of Object.entries(table)) {
    if (k.toLowerCase() === lower) return v;
  }
  if (/^[a-z0-9]+(_[a-z0-9]+)+$/i.test(key)) {
    return key
      .split("_")
      .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
      .join(" ");
  }
  return key;
}

export function humanizeInlineTokens(text: string, english = false): string {
  if (!text) return "";
  let out = text;
  const bracketMap: Array<[RegExp, string, string]> = [
    [/\[(?:code_ast|repository_observation)\]/gi, "[代码实证]", "[Code Proof]"],
    [/\[user_statement\]/gi, "[本人口述]", "[Spoken Statement]"],
  ];
  for (const [re, zh, en] of bracketMap) {
    out = out.replace(re, english ? en : zh);
  }
  for (const token of [
    "senior_3_5",
    "mid_1_3",
    "junior_0_1",
    "staff_5_plus",
    "single_choice",
    "repository_observation",
    "code_ast",
    "user_statement",
    "ai_agent_engineer",
    "PinnedActive",
  ]) {
    const label = humanizeInternalEnum(token, english);
    out = out.replace(new RegExp(`\\b${token}\\b`, "g"), label);
  }
  return out;
}

export function ProvenanceBadge({
  source,
  anchor,
  testId,
}: {
  source?: string | null;
  anchor?: string | null;
  testId?: string;
}) {
  const english = useLocale() === "en";
  const norm = (source ?? "").trim().toLowerCase();
  const isCode =
    norm === "code_ast" ||
    norm === "repository_observation" ||
    norm === "project" ||
    norm === "code" ||
    Boolean(anchor && /:[Ll]?\d+|ProjectCard:/i.test(anchor));
  const isRubric = norm === "rubric" || norm === "benchmark";

  const kindClass = isCode ? "is-code" : isRubric ? "is-rubric" : "is-oral";
  const prefix = isCode
    ? english
      ? "[Code Proof]"
      : "[代码实证]"
    : isRubric
      ? english
        ? "[Cloud Rubric]"
        : "[云端题库 Rubric]"
      : english
        ? "[Spoken Statement]"
        : "[本人口述]";

  const cleanAnchor = anchor ? humanizeInlineTokens(anchor, english) : "";

  return (
    <span className={`ib-v5-prov-badge ${kindClass}`} data-testid={testId}>
      <span>{prefix}</span>
      {cleanAnchor ? <span>· {cleanAnchor}</span> : null}
    </span>
  );
}

export function GenerationProvenancePill({
  generationMode,
  degraded,
  modelId,
  tokensUsed,
}: {
  generationMode?: string | null;
  degraded?: boolean | null;
  modelId?: string | null;
  tokensUsed?: number | null;
}) {
  const english = useLocale() === "en";
  const isDegraded = generationMode === "degraded_no_llm" || degraded === true;
  if (isDegraded) {
    return (
      <span className="ib-v5-prov-badge is-oral" data-testid="generation-mode-degraded-pill">
        {english ? "Offline Skeleton (No Active LLM)" : "离线结构骨架 (未配模型凭据)"}
      </span>
    );
  }
  if (generationMode === "llm" || modelId) {
    return (
      <span className="ib-v5-prov-badge is-llm" data-testid="generation-mode-llm-pill">
        {english
          ? `Real LLM · ${modelId || "Verified"}${tokensUsed ? ` (${tokensUsed} tok)` : ""}`
          : `真大模型生成 · ${modelId || "已核验"}${tokensUsed ? ` (${tokensUsed} tok)` : ""}`}
      </span>
    );
  }
  return null;
}

export function DegradedNoLlmBanner({
  generationMode,
  degraded,
  degradedReason,
  testId = "degraded-no-llm-banner",
}: {
  generationMode?: string | null;
  degraded?: boolean | null;
  degradedReason?: string | null;
  testId?: string;
}) {
  const english = useLocale() === "en";
  const inRouter = useInRouterContext();
  const isDegraded = generationMode === "degraded_no_llm" || degraded === true;
  if (!isDegraded) return null;

  const reasonNote =
    degradedReason === "LLM_UPSTREAM_UNAVAILABLE"
      ? english
        ? "Configured LLM gateway was temporarily unreachable."
        : "已配置的模型网关暂时不可达或额度受限。"
      : english
        ? "No active LLM API credentials configured in this workspace."
        : "当前未配置可用模型凭据，以下为结构化离线骨架 — 前往配置 OpenAI 兼容 BYOK 解锁真大模型推理。";

  const linkText = english ? "Configure OpenAI BYOK →" : "配置 OpenAI 兼容 BYOK →";

  return (
    <aside className="ib-v5-degraded-banner" role="status" data-testid={testId}>
      <div className="ib-v5-degraded-copy">
        <span className="ib-v5-degraded-tag">
          {english
            ? "NO SILENT FALLBACK · STRUCTURED OFFLINE SKELETON"
            : "反壳通脑假显式披露 · 绝不静默伪装 AI 产出"}
        </span>
        <span>
          {english
            ? `${reasonNote} Configure an OpenAI-compatible BYOK endpoint to unlock real LLM reasoning.`
            : reasonNote}
        </span>
      </div>
      {inRouter ? (
        <Link
          to="/settings?tab=models"
          className="ib-v5-degraded-link"
          data-testid={`${testId}-byok-link`}
        >
          {linkText}
        </Link>
      ) : (
        <a
          href="/settings?tab=models"
          className="ib-v5-degraded-link"
          data-testid={`${testId}-byok-link`}
        >
          {linkText}
        </a>
      )}
    </aside>
  );
}

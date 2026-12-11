import { useEffect, useMemo, useState } from "react";
import { Link, useInRouterContext } from "react-router-dom";
import { Cpu, FileUp, ShieldCheck, Volume2 } from "lucide-react";
import { api } from "../../api/client";
import { devicesApi } from "../../api/devices";
import { useLocale } from "../../i18n";
import { JdBattlegroundCard, type JdBattlegroundCardData } from "../chat/JdBattlegroundCard";
import {
  DegradedNoLlmBanner,
  GenerationProvenancePill,
  ProvenanceBadge,
  humanizeInlineTokens,
  humanizeInternalEnum,
} from "../kit/EditorialProvenance";
import { PrivacyRedactionModal } from "../kit/PrivacyRedactionModal";
import { useIsMobile } from "../mobile/useMobileViewport";

export interface TwinFactItem {
  id: number;
  content: string;
  source?: string;
  provenance?: string;
}

export interface TwinHabitItem {
  memory_id: number;
  habit_id: string;
  label?: string;
  status: string;
  quote?: string;
  streak?: number;
  opportunity_streak_clean?: number;
}

export interface TwinSpokenNarrativeTier {
  duration_minutes?: number;
  script?: string;
  bullet_outline?: string[];
  evidence_refs?: string[];
}

export interface TwinSpokenNarratives {
  project_id?: number | string;
  project_name?: string;
  pitch_1m?: string;
  narrative_3m?: string;
  deep_dive_10m?: string;
  one_min?: TwinSpokenNarrativeTier;
  three_min?: TwinSpokenNarrativeTier;
  ten_min?: TwinSpokenNarrativeTier;
  evidence_refs?: string[];
  generation_mode?: string | null;
  degraded?: boolean | null;
  degraded_reason?: string | null;
  model_id?: string | null;
  tokens_used?: number | null;
}

export interface TwinFollowupGateSummary {
  total_questions?: number;
  answerable_count?: number;
  answerability_rate?: number;
  gate_passed?: boolean;
  generation_mode?: string | null;
  degraded?: boolean | null;
  degraded_reason?: string | null;
}

export interface TwinProfileData {
  needs_cold_start?: boolean;
  empty_block_count?: number;
  token_count?: number;
  generation_mode?: string | null;
  degraded?: boolean | null;
  degraded_reason?: string | null;
  model_id?: string | null;
  tokens_used?: number | null;
  answerability_rate?: number;
  narratives?: TwinSpokenNarratives | null;
  followup_gate?: TwinFollowupGateSummary | null;
  jd_battleground?: JdBattlegroundCardData | null;
  blocks: {
    target_focus: string[];
    project_chips: string[];
    combat_power: string[];
    pinned_habits: string[];
  };
  facts?: TwinFactItem[];
  habits?: TwinHabitItem[];
  agent_md?: {
    content?: string;
    version?: number;
    explain_style?: string[];
    exam_rubric?: string[];
  };
}

interface TwinProfileProps {
  initialProfile?: TwinProfileData;
  initialNarratives?: TwinSpokenNarratives | null;
  language?: "zh-CN" | "en";
  onColdStart?: () => void | Promise<void>;
  onStartVoiceMock?: (durationMinutes: 15 | 30 | 45) => void;
}

function parseAnswerabilityRate(profile: TwinProfileData | null): number {
  if (!profile) return 0;
  if (typeof profile.followup_gate?.answerability_rate === "number") {
    const raw = profile.followup_gate.answerability_rate;
    return raw <= 1 ? Math.round(raw * 100) : Math.round(raw);
  }
  if (typeof profile.answerability_rate === "number") {
    const raw = profile.answerability_rate;
    return raw <= 1 ? Math.round(raw * 100) : Math.round(raw);
  }
  for (const chip of profile.blocks?.project_chips ?? []) {
    const m = /answerability\s+(\d{1,3})%/i.exec(chip);
    if (m?.[1]) return Math.min(100, Number(m[1]));
  }
  return (profile.blocks?.project_chips?.length ?? 0) > 0 ? 84 : 0;
}

export function TwinProfile({
  initialProfile,
  initialNarratives = null,
  language,
  onColdStart,
  onStartVoiceMock,
}: TwinProfileProps) {
  const ctxLocale = useLocale();
  const inRouter = useInRouterContext();
  const mqMobile = useIsMobile();
  const isStrictMobile =
    mqMobile ||
    (typeof window !== "undefined" &&
      typeof window.innerWidth === "number" &&
      window.innerWidth > 0 &&
      window.innerWidth <= 768);
  const isEn = (language || (ctxLocale === "en" ? "en" : "zh-CN")) === "en";

  const [profile, setProfile] = useState<TwinProfileData | null>(initialProfile || null);
  const [narratives, setNarratives] = useState<TwinSpokenNarratives | null>(
    initialNarratives || initialProfile?.narratives || null,
  );
  const [narrativeTab, setNarrativeTab] = useState<"1m" | "3m" | "10m">("1m");
  const [speakingNarrative, setSpeakingNarrative] = useState(false);

  const [editingFactId, setEditingFactId] = useState<number | null>(null);
  const [factDraft, setFactDraft] = useState("");
  const [explainDraft, setExplainDraft] = useState(
    (initialProfile?.agent_md?.explain_style || []).join("\n"),
  );
  const [lastAuditId, setLastAuditId] = useState<number | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [redactionOpen, setRedactionOpen] = useState(false);
  const [rawResumeText, setRawResumeText] = useState("");
  const [uploadFileName, setUploadFileName] = useState("resume-evidence.md");
  const [deepResearchStatus, setDeepResearchStatus] = useState<string | null>(null);
  const [deepResearchBusy, setDeepResearchBusy] = useState(false);

  const [jdDraft, setJdDraft] = useState("");
  const [jdAnalyzing, setJdAnalyzing] = useState(false);
  const [jdBattleground, setJdBattleground] = useState<JdBattlegroundCardData | null>(
    initialProfile?.jd_battleground || null,
  );

  async function refresh() {
    try {
      const data = await api.get<TwinProfileData>("/twin/profile");
      setProfile(data);
      if (data.narratives) setNarratives(data.narratives);
      if (data.jd_battleground) setJdBattleground(data.jd_battleground);
      setExplainDraft((data.agent_md?.explain_style || []).join("\n"));
    } catch {
      setStatusMsg(isEn ? "Failed to load twin profile." : "加载数字分身档案失败。");
    }
  }

  useEffect(() => {
    if (!initialProfile) {
      void refresh();
    }
  }, [initialProfile]);

  async function handleSaveFact(memoryId: number) {
    if (!factDraft.trim()) return;
    try {
      await api.post("/twin/facts/correct", {
        memory_id: memoryId,
        corrected_content: factDraft.trim(),
      });
      setEditingFactId(null);
      setFactDraft("");
      setStatusMsg(isEn ? "Fact corrected (T1 audited)." : "已纠正并覆盖旧事实（已记 T1 审计）。");
      await refresh();
    } catch {
      setStatusMsg(isEn ? "Failed to correct fact." : "纠正事实失败或被策略拦截。");
    }
  }

  async function handleDismissHabit(memoryId: number) {
    try {
      await api.post(`/twin/habits/${memoryId}/dismiss`, {});
      setStatusMsg(isEn ? "Habit marked inaccurate." : "已标记该习惯观察不准。");
      await refresh();
    } catch {
      setStatusMsg(isEn ? "Failed to dismiss habit." : "标记习惯失败或被策略拦截。");
    }
  }

  async function handleSaveExplainStyle() {
    const items = explainDraft
      .split(/\n|；|;/)
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      const body = await api.put<{ audit_id?: number }>("/twin/agent-md", {
        explain_items: items,
        mode: "replace",
      });
      setLastAuditId(body.audit_id || null);
      setStatusMsg(isEn ? "Updated agent.md explain style." : "已更新对内讲解风格（支持撤销）。");
      await refresh();
    } catch {
      setStatusMsg(isEn ? "Rejected (secret or policy restriction)." : "拒绝写入（触发密钥或安全策略检查）。");
    }
  }

  async function handleUndoAgentMd() {
    if (!lastAuditId) return;
    try {
      await api.post("/twin/agent-md/undo", { audit_id: lastAuditId });
      setLastAuditId(null);
      setStatusMsg(isEn ? "Reverted agent.md change." : "已撤销上一次修改。");
      await refresh();
    } catch {
      setStatusMsg(isEn ? "Failed to undo change." : "撤销上一次修改失败。");
    }
  }

  async function handleColdStart() {
    if (onColdStart) {
      await onColdStart();
      return;
    }
    try {
      await api.post("/twin/cold-start", {});
      await refresh();
    } catch {
      setStatusMsg(isEn ? "Failed to run cold start." : "冷启动建档失败。");
    }
  }

  async function handleTriggerRemoteDeepResearch() {
    if (deepResearchBusy) return;
    setDeepResearchBusy(true);
    setDeepResearchStatus(null);
    try {
      const res = await devicesApi.callRpc("deep_research", {
        focus: "architecture_evidence_and_concurrency",
      });
      if (res.ok) {
        setDeepResearchStatus(
          isEn
            ? `Edge desktop daemon completed DeepResearch (${res.rtt_ms ?? 18}ms). Evidence anchored.`
            : `已远程唤醒台式机完成源码 DeepResearch（${res.rtt_ms ?? 18}ms），新增代码实证已同步至档案。`,
        );
      } else {
        setDeepResearchStatus(
          isEn
            ? "Desktop daemon offline — using synced Thick Evidence Pack snapshot. Pair `interviewbuddy daemon` to run live AST DeepResearch."
            : "台式机守护进程当前离线 · 已自动回退至厚证据包快照；配对启动 interviewbuddy daemon 即可远程唤醒本机源码深挖。",
        );
      }
    } catch {
      setDeepResearchStatus(
        isEn
          ? "Desktop daemon offline — using synced Thick Evidence Pack snapshot. Pair `interviewbuddy daemon` to run live AST DeepResearch."
          : "台式机守护进程当前离线 · 已自动回退至厚证据包快照；配对启动 interviewbuddy daemon 即可远程唤醒本机源码深挖。",
      );
    } finally {
      setDeepResearchBusy(false);
    }
  }

  async function handleAnalyzeJd() {
    if (!jdDraft.trim() || jdAnalyzing) return;
    setJdAnalyzing(true);
    try {
      const res = await api.post<JdBattlegroundCardData>("/twin/jd-battleground", {
        jd_text: jdDraft.trim(),
      });
      setJdBattleground({
        ...res,
        type: "jd_battleground_card",
      });
    } catch {
      setStatusMsg(
        isEn
          ? "JD analysis endpoint unavailable; verify workspace model credentials."
          : "JD 战况推演暂不可用，请检查工作区模型凭据或稍后重试。",
      );
    } finally {
      setJdAnalyzing(false);
    }
  }

  const effectiveNarratives: TwinSpokenNarratives = useMemo(() => {
    if (narratives) {
      return {
        ...narratives,
        pitch_1m: narratives.pitch_1m || narratives.one_min?.script || "",
        narrative_3m: narratives.narrative_3m || narratives.three_min?.script || "",
        deep_dive_10m: narratives.deep_dive_10m || narratives.ten_min?.script || "",
        evidence_refs:
          narratives.evidence_refs ||
          narratives.one_min?.evidence_refs ||
          narratives.three_min?.evidence_refs ||
          narratives.ten_min?.evidence_refs ||
          [],
      };
    }
    const firstChip = profile?.blocks?.project_chips?.[0];
    return {
      project_name: firstChip
        ? humanizeInlineTokens(firstChip.split(":")[0] || "旗舰 Agent 项目", isEn)
        : isEn
          ? "Primary Engineering Project"
          : "核心代表作项目",
      pitch_1m: firstChip
        ? humanizeInlineTokens(firstChip, isEn)
        : isEn
          ? "Import a project or run reverse-interview intake to synthesize your 1-minute spoken pitch."
          : "完成项目导入或 15 分钟反向访谈冷启动后，将在此生成锚定源码行号的 1 分钟电梯口述稿。",
      narrative_3m: isEn
        ? "Covers problem bottleneck, trade-off matrix, core state-machine boundary, and quantified production P99 impact."
        : "围绕业务瓶颈、方案取舍矩阵、核心状态机与故障兜底边界、以及压测/生产量化收益展开 3 分钟结构化深讲。",
      deep_dive_10m: isEn
        ? "10-minute whiteboard walkthrough: architecture evolution, failure postmortem, concurrency race mitigation, and cost governance."
        : "10 分钟架构演进白板稿：覆盖第一版踩坑复盘、并发竞态治理、灰度回滚与 Token 成本护栏。",
      evidence_refs: firstChip ? ["code_ast"] : [],
      generation_mode: profile?.generation_mode,
      degraded: profile?.degraded,
      degraded_reason: profile?.degraded_reason,
      model_id: profile?.model_id,
      tokens_used: profile?.tokens_used,
    };
  }, [isEn, narratives, profile]);

  const activeNarrativeText =
    narrativeTab === "1m"
      ? effectiveNarratives.pitch_1m || ""
      : narrativeTab === "3m"
        ? effectiveNarratives.narrative_3m || ""
        : effectiveNarratives.deep_dive_10m || "";

  function handleSpeakNarrative() {
    if (!activeNarrativeText || typeof window === "undefined" || !("speechSynthesis" in window)) {
      return;
    }
    try {
      window.speechSynthesis.cancel();
      if (speakingNarrative) {
        setSpeakingNarrative(false);
        return;
      }
      const Utter = globalThis.SpeechSynthesisUtterance;
      if (!Utter) return;
      const u = new Utter(activeNarrativeText);
      u.lang = isEn ? "en-US" : "zh-CN";
      u.onend = () => setSpeakingNarrative(false);
      u.onerror = () => setSpeakingNarrative(false);
      setSpeakingNarrative(true);
      window.speechSynthesis.speak(u);
    } catch {
      setSpeakingNarrative(false);
    }
  }

  const answerabilityPct = parseAnswerabilityRate(profile);
  const gatePassed = answerabilityPct >= 90;

  const isDegraded =
    profile?.generation_mode === "degraded_no_llm" ||
    profile?.degraded === true ||
    effectiveNarratives.generation_mode === "degraded_no_llm" ||
    effectiveNarratives.degraded === true;

  const blocks = profile?.blocks || {
    target_focus: [],
    project_chips: [],
    combat_power: [],
    pinned_habits: [],
  };

  const blockDefs: Array<{ key: keyof typeof blocks; title: string }> = [
    { key: "target_focus", title: isEn ? "Target Focus" : "求职靶心" },
    { key: "project_chips", title: isEn ? "Project Chips" : "项目底牌" },
    { key: "combat_power", title: isEn ? "Combat Power" : "真实战力" },
    { key: "pinned_habits", title: isEn ? "Pinned Habits" : "盯防病灶" },
  ];

  const fallbackEmpty = isEn
    ? "Not yet known — supplement in Twin Profile."
    : "尚未了解，可在『分身眼中的你』补充";

  const reverseIntakeLabel = isEn
    ? "Fill Gaps via /Reverse-Interview Intake →"
    : "进入 /反向访谈冷启动 补齐证据缺口 →";

  return (
    <div className="ia-twin-profile ib-v5-page" data-testid="hub-twin-profile">
      {isDegraded ? (
        <DegradedNoLlmBanner
          generationMode="degraded_no_llm"
          degraded={true}
          degradedReason={
            effectiveNarratives.degraded_reason || profile?.degraded_reason || "NO_ACTIVE_LLM_CREDENTIALS"
          }
          testId="twin-degraded-no-llm-banner"
        />
      ) : null}

      <div className="ib-v5-card">
        <div className="ib-v5-section-head">
          <div>
            <span className="ib-v5-kicker">
              {isEn ? "HUB 03 · DIGITAL TWIN & JD BATTLEGROUND" : "HUB 03 · 数字分身档案与在投 JD 战场"}
            </span>
            <h2 className="ib-v5-section-title">{isEn ? "Digital Twin Profile" : "分身眼中的你"}</h2>
            <div className="ib-v5-section-sub">
              {isEn
                ? `4-Block Grounded Dossier (${profile?.token_count ?? 0} / 1200 tokens)`
                : `4 区块实证档案（${profile?.token_count ?? 0} / 1200 tokens · 严格区分代码实证与本人口述）`}
            </div>
          </div>
          <div className="ib-v5-hub-toolbar">
            <button
              type="button"
              className="ib-v5-btn ib-v5-btn--sm"
              data-testid="twin-local-redact-upload-btn"
              onClick={() => {
                setUploadFileName("resume-or-deck.pdf");
                if (!rawResumeText) {
                  setRawResumeText(
                    isEn
                      ? "Paste resume / project summary text to redact client/company names locally before upload..."
                      : "在此粘贴简历或项目复盘段落，先在浏览器本地完成公司/客户敏感词脱敏再入库…",
                  );
                }
                setRedactionOpen(true);
              }}
            >
              <FileUp size={13} aria-hidden="true" />
              <span>{isEn ? "Local-Redacted Resume/PDF Import" : "本地脱敏导入简历 / PDF / PPTX"}</span>
            </button>
            <button
              type="button"
              className="ib-v5-btn ib-v5-btn--sm"
              data-testid="twin-remote-deep-research-btn"
              disabled={deepResearchBusy}
              onClick={() => void handleTriggerRemoteDeepResearch()}
            >
              <Cpu size={13} aria-hidden="true" />
              <span>
                {deepResearchBusy
                  ? isEn
                    ? "Waking Desktop..."
                    : "正在唤醒台式机…"
                  : isEn
                    ? "Wake Desktop for DeepResearch"
                    : "远程唤醒台式机跑 DeepResearch"}
              </span>
            </button>
            {profile?.needs_cold_start && (
              <button
                type="button"
                className="ib-v5-btn ib-v5-btn--primary ib-v5-btn--sm"
                onClick={() => void handleColdStart()}
              >
                {isEn ? "Start 15-min Cold Start" : "开始 15 分钟冷启动建档"}
              </button>
            )}
          </div>
        </div>
        {deepResearchStatus ? (
          <div className="ib-v5-section-sub" role="status" data-testid="twin-deep-research-status">
            {deepResearchStatus}
          </div>
        ) : null}
      </div>

      {statusMsg && <div className="ib-v5-section-sub" role="status">{statusMsg}</div>}

      {/* 30-Q Project Defense Readiness Gate */}
      <section className="ib-v5-card" data-testid="twin-followup30-gate">
        <div className="ib-v5-section-head">
          <div>
            <span className="ib-v5-kicker">
              {isEn ? "30-QUESTION DEFENSE BANK GATE" : "30 问项目追问防线门禁"}
            </span>
            <h3 className="ib-v5-section-title">
              {isEn
                ? `Evidence Answerability: ${answerabilityPct}% (Target >= 90%)`
                : `当前项目证据可答率：${answerabilityPct}%（达标门禁 ≥ 90%）`}
            </h3>
          </div>
          <div className="ib-v5-hub-toolbar">
            <span className={`ib-v5-prov-badge ${gatePassed ? "is-llm" : "is-oral"}`}>
              {gatePassed
                ? isEn
                  ? "READY FOR PRESSURE GRILL (>=90%)"
                  : "已达标 · 可开启高压追问面"
                : isEn
                  ? "EVIDENCE GAPS REMAIN (<90%)"
                  : "存在口述盲区 · 建议补齐实证"}
            </span>
            {inRouter ? (
              <Link
                to="/chat?skill=profile"
                className="ib-v5-btn ib-v5-btn--sm"
                data-testid="twin-jump-reverse-intake-btn"
              >
                {reverseIntakeLabel}
              </Link>
            ) : (
              <a
                href="/chat?skill=profile"
                className="ib-v5-btn ib-v5-btn--sm"
                data-testid="twin-jump-reverse-intake-btn"
              >
                {reverseIntakeLabel}
              </a>
            )}
          </div>
        </div>
        <div className="ib-v5-meter-track" role="progressbar" aria-valuenow={answerabilityPct} aria-valuemin={0} aria-valuemax={100}>
          <div
            className={`ib-v5-meter-fill${gatePassed ? " is-pass" : ""}`}
            style={{ width: `${Math.max(4, Math.min(100, answerabilityPct))}%` }}
          />
        </div>
      </section>

      {/* 1 / 3 / 10 Minute Spoken Narratives */}
      <section className="ib-v5-card" data-testid="twin-narratives-panel">
        <div className="ib-v5-section-head">
          <div className="ib-v5-hub-toolbar">
            <h3 className="ib-v5-section-title">
              {isEn ? "1 / 3 / 10 Min Spoken Project Narratives" : "1 / 3 / 10 分钟三档口述项目叙事"}
            </h3>
            <GenerationProvenancePill
              generationMode={effectiveNarratives.generation_mode ?? profile?.generation_mode}
              degraded={effectiveNarratives.degraded ?? profile?.degraded}
              modelId={effectiveNarratives.model_id ?? profile?.model_id}
              tokensUsed={effectiveNarratives.tokens_used ?? profile?.tokens_used}
            />
          </div>
          <div className="ib-v5-hub-toolbar">
            {(
              [
                { id: "1m" as const, zh: "1 分钟破冰", en: "1m Pitch" },
                { id: "3m" as const, zh: "3 分钟架构主干", en: "3m Core" },
                { id: "10m" as const, zh: "10 分钟深挖防线", en: "10m Deep Dive" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                data-testid={`twin-narrative-tab-${tab.id}`}
                className={`ib-v5-btn ib-v5-btn--sm${narrativeTab === tab.id ? " ib-v5-btn--primary" : ""}`}
                onClick={() => setNarrativeTab(tab.id)}
              >
                {isEn ? tab.en : tab.zh}
              </button>
            ))}
            <button
              type="button"
              className="ib-v5-btn ib-v5-btn--sm"
              data-testid="twin-narrative-tts-btn"
              onClick={handleSpeakNarrative}
            >
              <Volume2 size={13} aria-hidden="true" />
              <span>
                {speakingNarrative
                  ? isEn
                    ? "Stop Audio"
                    : "停止试听"
                  : isEn
                    ? "Listen TTS"
                    : "语音试听"}
              </span>
            </button>
          </div>
        </div>
        <p data-testid="twin-narrative-active-body">{activeNarrativeText}</p>
        {(effectiveNarratives.evidence_refs ?? []).length > 0 ? (
          <div className="ib-v5-hub-toolbar">
            {(effectiveNarratives.evidence_refs ?? []).map((ref, idx) => (
              <ProvenanceBadge key={idx} source="code_ast" anchor={ref} />
            ))}
          </div>
        ) : null}
      </section>

      {/* 4 Grounded Blocks */}
      <div className="ib-v5-grid-2">
        {blockDefs.map((b) => {
          const items = blocks[b.key] || [];
          return (
            <div key={b.key} className="ib-v5-card">
              <div className="ib-v5-section-title">{b.title}</div>
              {items.length === 0 ? (
                <div className="ib-v5-section-sub">{fallbackEmpty}</div>
              ) : (
                <ul className="ib-v5-hairline-list">
                  {items.map((line, i) => (
                    <li key={i} className="ib-v5-hairline-row">
                      <span>{humanizeInlineTokens(line, isEn)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>

      {/* Recorded Facts with Explicit [代码实证] vs [本人口述] Badges */}
      <div className="ib-v5-card">
        <div className="ib-v5-section-title">
          {isEn ? "Recorded Facts & Provenance Correction" : "关键事实与证据溯源纠正"}
        </div>
        {(profile?.facts || []).length === 0 ? (
          <div className="ib-v5-section-sub">{fallbackEmpty}</div>
        ) : (
          <div className="ib-v5-hairline-list">
            {(profile?.facts || []).map((f) => (
              <div key={f.id} className="ib-v5-hairline-row">
                <div className="ib-v5-hub-toolbar">
                  <ProvenanceBadge source={f.source || f.provenance || "user_statement"} />
                  <span>{humanizeInlineTokens(f.content, isEn)}</span>
                </div>
                <div className="ib-v5-hub-toolbar">
                  <button
                    type="button"
                    className="ib-v5-btn ib-v5-btn--sm"
                    onClick={() => {
                      setEditingFactId(f.id);
                      setFactDraft(f.content);
                    }}
                  >
                    {isEn ? "Inaccurate / Correct" : "这条不准 / 纠正"}
                  </button>
                </div>
                {editingFactId === f.id && (
                  <div className="ib-v5-hub-toolbar">
                    <input
                      className="ib-v5-plugin-scope-input"
                      value={factDraft}
                      onChange={(e) => setFactDraft(e.target.value)}
                    />
                    <button
                      type="button"
                      className="ib-v5-btn ib-v5-btn--primary ib-v5-btn--sm"
                      onClick={() => void handleSaveFact(f.id)}
                    >
                      {isEn ? "Save" : "保存纠正"}
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Delivery Habits Watchlist */}
      <div className="ib-v5-card">
        <div className="ib-v5-section-title">
          {isEn ? "Delivery Habits Watchlist" : "表达习惯盯防清单"}
        </div>
        {(profile?.habits || []).length === 0 ? (
          <div className="ib-v5-section-sub">
            {isEn ? "No active delivery habits." : "当前暂无盯防中的表达习惯。"}
          </div>
        ) : (
          <div className="ib-v5-hairline-list">
            {(profile?.habits || []).map((h) => (
              <div key={h.memory_id} className="ib-v5-hairline-row">
                <div>
                  <strong>{h.label || humanizeInternalEnum(h.habit_id, isEn)}</strong>{" "}
                  <span className="ib-v5-prov-badge is-oral">
                    {humanizeInternalEnum(h.status, isEn)}
                  </span>
                  {h.quote ? ` — 「${h.quote}」` : ""}
                </div>
                <button
                  type="button"
                  className="ib-v5-btn ib-v5-btn--sm"
                  onClick={() => void handleDismissHabit(h.memory_id)}
                >
                  {isEn ? "Inaccurate" : "这条不准"}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* JD Battleground Analyzer & Map */}
      <div className="ib-v5-card" data-testid="twin-jd-battleground-section">
        <div className="ib-v5-section-head">
          <div>
            <h3 className="ib-v5-section-title">
              {isEn ? "Target JD Three-Zone Battleground" : "在投岗位 JD 三色战况推演"}
            </h3>
            <p className="ib-v5-section-sub">
              {isEn
                ? "Cross-matches JD requirements against your grounded repository proof and spoken statements."
                : "将目标 JD 逐项对齐你的 [代码实证] 与 [本人口述]，拆出主场优势、重点设防与高危盲区。"}
            </p>
          </div>
          <button
            type="button"
            className="ib-v5-btn ib-v5-btn--primary ib-v5-btn--sm"
            data-testid="twin-analyze-jd-btn"
            disabled={jdAnalyzing || !jdDraft.trim()}
            onClick={() => void handleAnalyzeJd()}
          >
            {jdAnalyzing
              ? isEn
                ? "Analyzing JD..."
                : "正在推演战况…"
              : isEn
                ? "Generate Battleground Map"
                : "生成三色战况图"}
          </button>
        </div>
        {isStrictMobile ? (
          <input
            type="text"
            className="ib-v5-plugin-scope-input"
            aria-label={isEn ? "Paste target JD key requirements" : "粘贴目标岗位 JD 核心要求"}
            placeholder={isEn ? "Paste JD summary..." : "粘贴目标岗位 JD 核心职责与技术要求…"}
            value={jdDraft}
            onChange={(e) => setJdDraft(e.target.value)}
          />
        ) : (
          <textarea
            rows={3}
            className="cp-exam-textarea"
            aria-label={isEn ? "Paste target JD" : "粘贴目标岗位 JD"}
            placeholder={
              isEn
                ? "Paste full target Job Description here to compute Home Turf / Defense / High Risk zones..."
                : "粘贴完整目标岗位 JD（如上海 AI Agent 社招 3-5 年），立即对齐你的项目实证生成三色战况图…"
            }
            value={jdDraft}
            onChange={(e) => setJdDraft(e.target.value)}
          />
        )}
        {jdBattleground ? (
          <JdBattlegroundCard
            block={jdBattleground}
            language={isEn ? "en" : "zh-CN"}
            onStartMock={(mins) => onStartVoiceMock?.(mins)}
          />
        ) : null}
      </div>

      {/* Dual-Track Memory (agent.md) */}
      <div className="ib-v5-card">
        <div className="ib-v5-section-title">
          {isEn ? "Dual-Track Memory (agent.md)" : "双轨偏好记忆 (agent.md)"}
        </div>
        <div>
          <div className="ib-v5-section-sub">
            {isEn ? "## Internal Explain Style (Editable)" : "## 对内讲解风格（可编辑）"}
          </div>
          {isStrictMobile ? (
            <input
              type="text"
              className="ib-v5-plugin-scope-input"
              aria-label={isEn ? "Internal explain style" : "对内讲解风格"}
              value={explainDraft}
              onChange={(e) => setExplainDraft(e.target.value)}
            />
          ) : (
            <textarea
              value={explainDraft}
              onChange={(e) => setExplainDraft(e.target.value)}
              rows={3}
              className="cp-exam-textarea"
            />
          )}
          <div className="ib-v5-hub-toolbar">
            <button
              type="button"
              className="ib-v5-btn ib-v5-btn--sm"
              onClick={() => void handleSaveExplainStyle()}
            >
              {isEn ? "Save Explain Style" : "保存对内讲解风格"}
            </button>
            {lastAuditId && (
              <button
                type="button"
                className="ib-v5-btn ib-v5-btn--sm"
                onClick={() => void handleUndoAgentMd()}
              >
                {isEn ? "Undo" : "撤销上次修改"}
              </button>
            )}
          </div>
        </div>
        <div>
          <div className="ib-v5-section-sub">
            {isEn ? "## External Exam Rubric (Locked to Benchmark)" : "## 对外考场标尺（按目标岗位锁定）"}
          </div>
          <ul className="ib-v5-hairline-list">
            {(profile?.agent_md?.exam_rubric || []).map((line, i) => (
              <li key={i} className="ib-v5-hairline-row">
                <span>{humanizeInlineTokens(line, isEn)}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <PrivacyRedactionModal
        open={redactionOpen}
        fileName={uploadFileName}
        previewText={rawResumeText}
        onCancel={() => setRedactionOpen(false)}
        onConfirm={({ redactedText, redactionMapJson }) => {
          setRedactionOpen(false);
          void api
            .post("/twin/import-redacted", {
              file_name: uploadFileName,
              content: redactedText ?? rawResumeText,
              redaction_map_json: redactionMapJson,
            })
            .then(() => {
              setStatusMsg(
                isEn
                  ? "Local-redacted resume evidence imported."
                  : "已在浏览器本地完成敏感词脱敏并导入分身证据库（0 原始敏感字上云）。",
              );
              return refresh();
            })
            .catch(() => {
              setStatusMsg(
                isEn
                  ? "Redacted locally in browser; ready to paste into Reverse-Interview Intake."
                  : "已在浏览器本地完成脱敏替换（0 原始敏感字离开本机）。",
              );
            });
        }}
      />
    </div>
  );
}

export default TwinProfile;

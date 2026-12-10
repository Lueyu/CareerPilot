import { useEffect, useState, type CSSProperties } from "react";
import { useLocale } from "../../i18n";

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

export interface TwinProfileData {
  needs_cold_start?: boolean;
  empty_block_count?: number;
  token_count?: number;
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
  language?: "zh-CN" | "en";
  onColdStart?: () => void | Promise<void>;
}

const SHELL_STYLE: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 14,
  minWidth: 0,
  maxWidth: "100%",
  overflowWrap: "anywhere",
  color: "var(--cp-text, inherit)",
};

const PANEL_STYLE: CSSProperties = {
  border: "1px solid var(--cp-border, rgba(128,128,128,0.28))",
  borderRadius: 12,
  padding: 14,
  background: "var(--cp-surface, transparent)",
  minWidth: 0,
};

export function TwinProfile({ initialProfile, language, onColdStart }: TwinProfileProps) {
  const ctxLocale = useLocale();
  const isEn = (language || (ctxLocale === "en" ? "en" : "zh-CN")) === "en";
  const [profile, setProfile] = useState<TwinProfileData | null>(initialProfile || null);
  const [editingFactId, setEditingFactId] = useState<number | null>(null);
  const [factDraft, setFactDraft] = useState("");
  const [explainDraft, setExplainDraft] = useState(
    (initialProfile?.agent_md?.explain_style || []).join("\n"),
  );
  const [lastAuditId, setLastAuditId] = useState<number | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  async function refresh() {
    const res = await fetch("/api/v1/twin/profile", { credentials: "include" });
    if (res.ok) {
      const data: TwinProfileData = await res.json();
      setProfile(data);
      setExplainDraft((data.agent_md?.explain_style || []).join("\n"));
    }
  }

  useEffect(() => {
    if (!initialProfile) {
      void refresh();
    }
  }, [initialProfile]);

  async function handleSaveFact(memoryId: number) {
    if (!factDraft.trim()) return;
    const res = await fetch("/api/v1/twin/facts/correct", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ memory_id: memoryId, corrected_content: factDraft.trim() }),
    });
    if (res.ok) {
      setEditingFactId(null);
      setFactDraft("");
      setStatusMsg(isEn ? "Fact corrected (T1 audited)." : "已纠正并覆盖旧事实（已记 T1 审计）。");
      await refresh();
    }
  }

  async function handleDismissHabit(memoryId: number) {
    const res = await fetch(`/api/v1/twin/habits/${memoryId}/dismiss`, {
      method: "POST",
      credentials: "include",
    });
    if (res.ok) {
      setStatusMsg(isEn ? "Habit marked inaccurate." : "已标记该习惯观察不准。");
      await refresh();
    }
  }

  async function handleSaveExplainStyle() {
    const items = explainDraft
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
    const res = await fetch("/api/v1/twin/agent-md", {
      method: "PUT",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ explain_items: items, mode: "replace" }),
    });
    if (res.ok) {
      const body = await res.json();
      setLastAuditId(body.audit_id || null);
      setStatusMsg(isEn ? "Updated agent.md explain style." : "已更新对内讲解风格（支持撤销）。");
      await refresh();
    } else {
      setStatusMsg(isEn ? "Rejected (secret or policy restriction)." : "拒绝写入（触发密钥或安全策略检查）。");
    }
  }

  async function handleUndoAgentMd() {
    if (!lastAuditId) return;
    const res = await fetch("/api/v1/twin/agent-md/undo", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ audit_id: lastAuditId }),
    });
    if (res.ok) {
      setLastAuditId(null);
      setStatusMsg(isEn ? "Reverted agent.md change." : "已撤销上一次修改。");
      await refresh();
    }
  }

  async function handleColdStart() {
    if (onColdStart) {
      await onColdStart();
      return;
    }
    const res = await fetch("/api/v1/twin/cold-start", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.ok) {
      await refresh();
    }
  }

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

  return (
    <div className="ia-twin-profile" style={SHELL_STYLE}>
      <div style={{ ...PANEL_STYLE, display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 17 }}>{isEn ? "Digital Twin Profile" : "分身眼中的你"}</h2>
          <div style={{ fontSize: 12, opacity: 0.75 }}>
            {isEn
              ? `4-Block Card (${profile?.token_count ?? 0} / 1200 tokens)`
              : `4 区块卡片 (${profile?.token_count ?? 0} / 1200 tokens)`}
          </div>
        </div>
        {profile?.needs_cold_start && (
          <button
            type="button"
            onClick={handleColdStart}
            style={{
              padding: "7px 12px",
              borderRadius: 8,
              border: "none",
              background: "var(--cp-accent, #2563eb)",
              color: "#fff",
              fontSize: 13,
              cursor: "pointer",
            }}
          >
            {isEn ? "Start 15-min Cold Start" : "开始 15 分钟冷启动建档"}
          </button>
        )}
      </div>

      {statusMsg && <div style={{ fontSize: 12, opacity: 0.85 }}>{statusMsg}</div>}

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
          gap: 10,
          minWidth: 0,
        }}
      >
        {blockDefs.map((b) => {
          const items = blocks[b.key] || [];
          return (
            <div key={b.key} style={PANEL_STYLE}>
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>{b.title}</div>
              {items.length === 0 ? (
                <div style={{ fontSize: 12, opacity: 0.68 }}>{fallbackEmpty}</div>
              ) : (
                <ul style={{ margin: 0, paddingLeft: 16, display: "flex", flexDirection: "column", gap: 4 }}>
                  {items.map((line, i) => (
                    <li key={i} style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>{line}</li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>

      <div style={PANEL_STYLE}>
        <div style={{ fontSize: 14, fontWeight: 600, marginBottom: 8 }}>
          {isEn ? "Recorded Facts & Correction" : "关键事实与纠正"}
        </div>
        {(profile?.facts || []).length === 0 ? (
          <div style={{ fontSize: 12, opacity: 0.68 }}>{fallbackEmpty}</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {(profile?.facts || []).map((f) => (
              <div key={f.id} style={{ display: "flex", flexDirection: "column", gap: 4, borderBottom: "1px solid var(--cp-border, rgba(128,128,128,0.16))", paddingBottom: 6 }}>
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 6 }}>
                  <span style={{ fontSize: 13 }}>{f.content}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setEditingFactId(f.id);
                      setFactDraft(f.content);
                    }}
                    style={{ fontSize: 12, padding: "2px 8px", borderRadius: 6, cursor: "pointer" }}
                  >
                    {isEn ? "Inaccurate / Correct" : "这条不准 / 纠正"}
                  </button>
                </div>
                {editingFactId === f.id && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    <input
                      value={factDraft}
                      onChange={(e) => setFactDraft(e.target.value)}
                      style={{ flex: "1 1 200px", minWidth: 0, padding: "4px 8px", fontSize: 12 }}
                    />
                    <button type="button" onClick={() => handleSaveFact(f.id)} style={{ fontSize: 12, padding: "4px 10px" }}>
                      {isEn ? "Save" : "保存纠正"}
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      <div style={PANEL_STYLE}>
        <div style={{ fontSize: 14, fontWeight: 600, marginBottom: 8 }}>
          {isEn ? "Delivery Habits Watchlist" : "表达习惯盯防清单"}
        </div>
        {(profile?.habits || []).length === 0 ? (
          <div style={{ fontSize: 12, opacity: 0.68 }}>{isEn ? "No active delivery habits." : "当前暂无盯防中的表达习惯。"}</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {(profile?.habits || []).map((h) => (
              <div key={h.memory_id} style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <div style={{ fontSize: 12 }}>
                  <strong>{h.label || h.habit_id}</strong> ({h.status})
                  {h.quote ? ` — 「${h.quote}」` : ""}
                </div>
                <button
                  type="button"
                  onClick={() => handleDismissHabit(h.memory_id)}
                  style={{ fontSize: 12, padding: "2px 8px", borderRadius: 6, cursor: "pointer" }}
                >
                  {isEn ? "Inaccurate" : "这条不准"}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      <div style={{ ...PANEL_STYLE, display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ fontSize: 14, fontWeight: 600 }}>
          {isEn ? "Dual-Track Memory (agent.md)" : "双轨偏好记忆 (agent.md)"}
        </div>
        <div>
          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
            {isEn ? "## Internal Explain Style (Editable)" : "## 对内讲解风格（可编辑）"}
          </div>
          <textarea
            value={explainDraft}
            onChange={(e) => setExplainDraft(e.target.value)}
            rows={3}
            style={{ width: "100%", boxSizing: "border-box", padding: 8, fontSize: 12, borderRadius: 8 }}
          />
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 6 }}>
            <button type="button" onClick={handleSaveExplainStyle} style={{ fontSize: 12, padding: "5px 10px" }}>
              {isEn ? "Save Explain Style" : "保存对内讲解风格"}
            </button>
            {lastAuditId && (
              <button type="button" onClick={handleUndoAgentMd} style={{ fontSize: 12, padding: "5px 10px" }}>
                {isEn ? "Undo" : "撤销上次修改"}
              </button>
            )}
          </div>
        </div>
        <div>
          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
            {isEn ? "## External Exam Rubric (Locked to Benchmark)" : "## 对外考场标尺（按目标岗位锁定）"}
          </div>
          <ul style={{ margin: 0, paddingLeft: 16 }}>
            {(profile?.agent_md?.exam_rubric || []).map((line, i) => (
              <li key={i} style={{ fontSize: 12, opacity: 0.85 }}>{line}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

export default TwinProfile;

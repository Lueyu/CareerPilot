import { useState, type CSSProperties } from "react";
import { useLocale } from "../../i18n";

export interface JdBattlegroundItem {
  requirement: string;
  evidence?: string;
  reason?: string;
}

export interface JdBattlegroundCardData {
  id?: string;
  type: "jd_battleground_card";
  title?: string;
  summary?: string;
  jd_id?: number;
  jd_title?: string;
  company?: string;
  duration_minutes?: 15 | 30 | 45;
  green_home: JdBattlegroundItem[];
  yellow_defense: JdBattlegroundItem[];
  red_danger: JdBattlegroundItem[];
}

interface JdBattlegroundCardProps {
  block: JdBattlegroundCardData;
  language?: "zh-CN" | "en";
  onStartMock?: (durationMinutes: 15 | 30 | 45, block: JdBattlegroundCardData) => void;
}

const WRAP_STYLE: CSSProperties = {
  border: "1px solid var(--cp-border, rgba(128,128,128,0.28))",
  borderRadius: 12,
  padding: 14,
  background: "var(--cp-surface, transparent)",
  color: "var(--cp-text, inherit)",
  display: "flex",
  flexDirection: "column",
  gap: 10,
  minWidth: 0,
  maxWidth: "100%",
  overflowWrap: "anywhere",
};

const ZONE_BOX_STYLE: CSSProperties = {
  border: "1px solid var(--cp-border, rgba(128,128,128,0.22))",
  borderRadius: 8,
  padding: 10,
  minWidth: 0,
};

export function JdBattlegroundCard({ block, language, onStartMock }: JdBattlegroundCardProps) {
  const ctxLocale = useLocale();
  const isEn = (language || (ctxLocale === "en" ? "en" : "zh-CN")) === "en";
  const [duration, setDuration] = useState<15 | 30 | 45>(block.duration_minutes || 30);

  const zones: Array<{
    key: string;
    title: string;
    items: JdBattlegroundItem[];
    accent: string;
  }> = [
    {
      key: "green",
      title: isEn ? "🟢 Home Turf" : "🟢 主场（稳拿分）",
      items: block.green_home || [],
      accent: "#16a34a",
    },
    {
      key: "yellow",
      title: isEn ? "🟡 Defense Zone" : "🟡 防守（补深口径）",
      items: block.yellow_defense || [],
      accent: "#d97706",
    },
    {
      key: "red",
      title: isEn ? "🔴 High Risk" : "🔴 高危（短板兜底）",
      items: block.red_danger || [],
      accent: "#dc2626",
    },
  ];

  return (
    <section className="cp-jd-battleground-card" style={WRAP_STYLE} aria-label={block.jd_title || "JD Battleground"}>
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <div>
          <strong style={{ fontSize: 15 }}>
            {block.title || block.jd_title || (isEn ? "JD Battleground Map" : "在投 JD 战况图")}
          </strong>
          {block.company && <span style={{ marginLeft: 8, fontSize: 12, opacity: 0.75 }}>{block.company}</span>}
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 }}>
          {([15, 30, 45] as const).map((mins) => (
            <button
              key={mins}
              type="button"
              onClick={() => setDuration(mins)}
              style={{
                fontSize: 12,
                padding: "3px 8px",
                borderRadius: 6,
                border: "1px solid var(--cp-border, rgba(128,128,128,0.35))",
                background: duration === mins ? "var(--cp-accent, #2563eb)" : "transparent",
                color: duration === mins ? "#fff" : "inherit",
                cursor: "pointer",
              }}
            >
              {isEn ? `${mins}m` : `${mins}分钟`}
            </button>
          ))}
        </div>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
          gap: 8,
          minWidth: 0,
        }}
      >
        {zones.map((z) => (
          <div key={z.key} style={{ ...ZONE_BOX_STYLE, borderTop: `3px solid ${z.accent}` }}>
            <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>
              {z.title} ({z.items.length})
            </div>
            {z.items.length === 0 ? (
              <div style={{ fontSize: 12, opacity: 0.65 }}>{isEn ? "None" : "暂无条目"}</div>
            ) : (
              <ul style={{ margin: 0, paddingLeft: 16, display: "flex", flexDirection: "column", gap: 4 }}>
                {z.items.map((it, idx) => (
                  <li key={idx} style={{ fontSize: 12 }}>
                    <div style={{ fontWeight: 500 }}>{it.requirement}</div>
                    {(it.evidence || it.reason) && (
                      <div style={{ fontSize: 11, opacity: 0.75 }}>{it.evidence || it.reason}</div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>

      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <button
          type="button"
          onClick={() => onStartMock?.(duration, block)}
          style={{
            padding: "7px 14px",
            borderRadius: 8,
            border: "none",
            background: "var(--cp-accent, #2563eb)",
            color: "#fff",
            fontSize: 13,
            fontWeight: 600,
            cursor: "pointer",
          }}
        >
          {isEn ? `Start Voice Mock (${duration}m)` : `开始语音模拟面 (${duration} 分钟)`}
        </button>
      </div>
    </section>
  );
}

export default JdBattlegroundCard;

type EvidenceStatus = "PASS" | "PARTIAL" | "GAP" | "UNKNOWN";

type GaugeDomain = {
  key: string;
  name: string;
  current: number | null;
  target: number;
  status?: string;
};

type EvidenceGaugeProps = {
  domains: ReadonlyArray<GaugeDomain>;
  size?: number;
  subtitle?: string;
  unknownLabel?: string;
};

const GAUGE_CENTER = 84;
const GAUGE_OUTER_RADIUS = 70;
const GAUGE_INNER_RADIUS = 64;

function resolveDomainStatus(domain: GaugeDomain): EvidenceStatus {
  const explicit = (domain.status ?? "").trim().toUpperCase();
  if (
    domain.current === null ||
    !Number.isFinite(domain.current) ||
    domain.current < 0 ||
    explicit === "UNKNOWN"
  ) {
    return "UNKNOWN";
  }
  if (explicit === "PASS" || explicit === "MET" || explicit === "STRONG") {
    return "PASS";
  }
  if (explicit === "PARTIAL" || explicit === "NEAR") {
    return "PARTIAL";
  }
  if (explicit === "GAP" || explicit === "WEAK" || explicit === "MISSING") {
    return "GAP";
  }
  if (!Number.isFinite(domain.target) || domain.target < 0) {
    return "UNKNOWN";
  }
  if (domain.target === 0) {
    return "PASS";
  }
  const ratio = domain.current / domain.target;
  if (ratio >= 0.95) {
    return "PASS";
  }
  if (ratio >= 0.7) {
    return "PARTIAL";
  }
  return "GAP";
}

function polarToCartesian(cx: number, cy: number, radius: number, angleDeg: number) {
  const rad = ((angleDeg - 90) * Math.PI) / 180;
  return {
    x: Number((cx + radius * Math.cos(rad)).toFixed(3)),
    y: Number((cy + radius * Math.sin(rad)).toFixed(3)),
  };
}

function arcPath(cx: number, cy: number, radius: number, startDeg: number, endDeg: number): string {
  const start = polarToCartesian(cx, cy, radius, startDeg);
  const end = polarToCartesian(cx, cy, radius, endDeg);
  const largeArc = endDeg - startDeg > 180 ? 1 : 0;
  return `M ${start.x} ${start.y} A ${radius} ${radius} 0 ${largeArc} 1 ${end.x} ${end.y}`;
}

function formatArcTitle(domain: GaugeDomain, status: EvidenceStatus, unknownLabel: string): string {
  if (status === "UNKNOWN") {
    return `${domain.name} · ${unknownLabel}`;
  }
  const safeCurrent =
    domain.current !== null && Number.isFinite(domain.current) && domain.current >= 0
      ? String(domain.current)
      : "—";
  const safeTarget =
    Number.isFinite(domain.target) && domain.target >= 0 ? String(domain.target) : "—";
  return `${domain.name} · ${safeCurrent} / ${safeTarget}`;
}

/** Segmented capability evidence ring strictly separating UNKNOWN from zero. */
export function EvidenceGauge({
  domains,
  size = 156,
  subtitle = "已实证能力域",
  unknownLabel = "未知",
}: EvidenceGaugeProps) {
  const safeSize = Number.isFinite(size) && size > 0 ? size : 156;
  const resolved = domains.map((domain) => ({
    domain,
    status: resolveDomainStatus(domain),
  }));
  const count = resolved.length;
  const measured = resolved.filter((item) => item.status !== "UNKNOWN").length;

  const gapDeg = count >= 2 ? Math.min(10, 120 / count) : 0;
  const spanDeg = count >= 2 ? 360 / count - gapDeg : 0;

  return (
    <div
      className="cp-evidence-gauge"
      role="img"
      style={{ width: safeSize, height: safeSize }}
      aria-label={`${subtitle} ${measured} / ${count}`}
    >
      <svg
        className="cp-gauge-svg"
        viewBox="0 0 168 168"
        width={safeSize}
        height={safeSize}
        aria-hidden="true"
      >
        <circle
          cx={GAUGE_CENTER}
          cy={GAUGE_CENTER}
          r={GAUGE_INNER_RADIUS}
          fill="none"
          className="cp-gauge-inner-ring"
        />

        {count === 0 ? (
          <circle
            cx={GAUGE_CENTER}
            cy={GAUGE_CENTER}
            r={GAUGE_OUTER_RADIUS}
            fill="none"
            data-status="UNKNOWN"
            className="cp-gauge-arc cp-gauge-arc--UNKNOWN"
          />
        ) : null}

        {count === 1 ? (
          <circle
            cx={GAUGE_CENTER}
            cy={GAUGE_CENTER}
            r={GAUGE_OUTER_RADIUS}
            fill="none"
            data-status={resolved[0].status}
            className={`cp-gauge-arc cp-gauge-arc--${resolved[0].status}`}
          >
            <title>{formatArcTitle(resolved[0].domain, resolved[0].status, unknownLabel)}</title>
          </circle>
        ) : null}

        {count >= 2
          ? resolved.map(({ domain, status }, index) => {
              const start = index * (360 / count) + gapDeg / 2;
              const end = start + spanDeg;
              return (
                <path
                  key={domain.key}
                  data-status={status}
                  d={arcPath(GAUGE_CENTER, GAUGE_CENTER, GAUGE_OUTER_RADIUS, start, end)}
                  fill="none"
                  className={`cp-gauge-arc cp-gauge-arc--${status}`}
                >
                  <title>{formatArcTitle(domain, status, unknownLabel)}</title>
                </path>
              );
            })
          : null}
      </svg>

      <div className="cp-gauge-center" aria-hidden="true">
        <span className="cp-gauge-ratio cp-tabular">
          {measured} / {count}
        </span>
        <span className="cp-gauge-sub">{subtitle}</span>
      </div>
    </div>
  );
}

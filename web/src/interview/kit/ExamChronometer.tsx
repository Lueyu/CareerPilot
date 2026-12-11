import { useId } from "react";

type ExamChronometerProps = {
  remainingSeconds: number;
  totalSeconds: number;
  answeredCount: number;
  totalQuestions: number;
  label?: string;
  size?: number;
};

const CHRONO_CENTER = 96;
const CHRONO_RING_RADIUS = 72;
const CHRONO_TICK_COUNT = 60;

/** Formats remaining seconds as zero-padded MM:SS, clamping negatives and NaN to 00:00. */
export function formatChronometerTime(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  const minutes = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function tickEndpoint(radius: number, index: number) {
  const rad = ((index * 6 - 90) * Math.PI) / 180;
  return {
    x: Number((CHRONO_CENTER + radius * Math.cos(rad)).toFixed(3)),
    y: Number((CHRONO_CENTER + radius * Math.sin(rad)).toFixed(3)),
  };
}

/** Sapphire-dial exam chronometer with 60 precision ticks, progress arc, and warning state. */
export function ExamChronometer({
  remainingSeconds,
  totalSeconds,
  answeredCount,
  totalQuestions,
  label = "REMAINING",
  size = 176,
}: ExamChronometerProps) {
  const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const faceGradId = `cp-chrono-face-${safeId}`;

  const safeSize = Number.isFinite(size) && size > 0 ? size : 176;
  const safeRemaining = Number.isFinite(remainingSeconds) ? Math.max(0, remainingSeconds) : 0;
  const safeTotal = Number.isFinite(totalSeconds) && totalSeconds > 0 ? totalSeconds : 1;
  const ratio = Math.min(1, Math.max(0, safeRemaining / safeTotal));
  const isWarning = ratio <= 0.2;
  const formatted = formatChronometerTime(remainingSeconds);

  const circumference = 2 * Math.PI * CHRONO_RING_RADIUS;
  const dashOffset = circumference * (1 - ratio);

  return (
    <div
      role="timer"
      aria-live="off"
      aria-label={`${label} ${formatted}`}
      data-warning={isWarning ? "true" : "false"}
      className={`cp-chrono${isWarning ? " is-warning" : ""}`}
      style={{ width: safeSize, height: safeSize }}
    >
      <svg viewBox="0 0 192 192" width={safeSize} height={safeSize} aria-hidden="true">
        <defs>
          <radialGradient id={faceGradId} cx="50%" cy="38%" r="65%">
            <stop offset="0%" stopColor="var(--bg-surface, #FFFEFA)" />
            <stop offset="100%" stopColor="var(--bg-canvas, #FAF8F3)" />
          </radialGradient>
        </defs>

        <circle
          className="cp-chrono-bezel"
          cx={CHRONO_CENTER}
          cy={CHRONO_CENTER}
          r={90}
          fill="var(--bg-surface, #FFFEFA)"
        />

        <g className="cp-chrono-ticks">
          {Array.from({ length: CHRONO_TICK_COUNT }, (_, idx) => {
            const isMajor = idx % 5 === 0;
            const isActive = ratio > 0 && idx / CHRONO_TICK_COUNT < ratio;
            const p1 = tickEndpoint(isMajor ? 79 : 82, idx);
            const p2 = tickEndpoint(86, idx);
            return (
              <line
                key={idx}
                x1={p1.x}
                y1={p1.y}
                x2={p2.x}
                y2={p2.y}
                className={`cp-chrono-tick${isMajor ? " is-major" : ""}${isActive ? " is-active" : ""}`}
              />
            );
          })}
        </g>

        <circle
          className="cp-chrono-track"
          cx={CHRONO_CENTER}
          cy={CHRONO_CENTER}
          r={CHRONO_RING_RADIUS}
          fill="none"
        />
        <circle
          className="cp-chrono-progress"
          cx={CHRONO_CENTER}
          cy={CHRONO_CENTER}
          r={CHRONO_RING_RADIUS}
          fill="none"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          strokeOpacity={ratio === 0 ? 0 : 1}
          transform={`rotate(-90 ${CHRONO_CENTER} ${CHRONO_CENTER})`}
        />
      </svg>

      <div className="cp-chrono-center">
        <span className="cp-chrono-label">{label}</span>
        <span className="cp-chrono-time cp-tabular">{formatted}</span>
        <span className="cp-chrono-answered cp-tabular">
          {answeredCount} / {totalQuestions}
        </span>
      </div>
    </div>
  );
}

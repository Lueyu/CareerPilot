import { type KeyboardEvent, type PointerEvent, useEffect, useId, useRef } from "react";

interface KnobDetent<T extends string | number> {
  value: T;
  label: string;
  shortLabel?: string;
}

type RotaryKnobProps<T extends string | number> = {
  title: string;
  value: T;
  detents: readonly KnobDetent<T>[];
  onChange: (value: T) => void;
  size?: number;
  accentTone?: "indigo" | "amber" | "emerald";
};

const TICK_COUNT = 25;
const MIN_ANGLE = -135;
const MAX_ANGLE = 135;
const DIAL_CENTER = 70;
const ARC_RADIUS = 56;
const DRAG_STEP_PX = 22;
const WHEEL_STEP_PX = 24;

const TONE_ACCENT_COLOR: Record<"indigo" | "amber" | "emerald", string> = {
  indigo: "var(--cp-accent-solid, #5c56dc)",
  amber: "var(--cp-status-partial-fg, #d97706)",
  emerald: "var(--cp-status-pass-fg, #10b981)",
};

/** Maps a detent index linearly across [-135, 135] degrees, clamping out-of-range indices. */
export function detentAngleForIndex(index: number, total: number): number {
  if (!Number.isFinite(total) || total <= 1) {
    return 0;
  }
  const clamped = Number.isNaN(index) ? 0 : Math.min(total - 1, Math.max(0, index));
  return MIN_ANGLE + (clamped / (total - 1)) * (MAX_ANGLE - MIN_ANGLE);
}

function polarPoint(cx: number, cy: number, radius: number, knobDeg: number) {
  const rad = ((knobDeg - 90) * Math.PI) / 180;
  return {
    x: Number((cx + radius * Math.cos(rad)).toFixed(3)),
    y: Number((cy + radius * Math.sin(rad)).toFixed(3)),
  };
}

function describeArc(
  cx: number,
  cy: number,
  radius: number,
  startDeg: number,
  endDeg: number,
): string {
  const start = polarPoint(cx, cy, radius, startDeg);
  const end = polarPoint(cx, cy, radius, endDeg);
  const largeArc = endDeg - startDeg > 180 ? 1 : 0;
  return `M ${start.x} ${start.y} A ${radius} ${radius} 0 ${largeArc} 1 ${end.x} ${end.y}`;
}

/** Machined rotary detent knob supporting keyboard, non-passive wheel, pointer drag, and detent buttons. */
export function RotaryKnob<T extends string | number>({
  title,
  value,
  detents,
  onChange,
  size = 136,
  accentTone = "indigo",
}: RotaryKnobProps<T>) {
  const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const capGradId = `cp-knob-cap-${safeId}`;
  const dialRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    startY: number;
    startIndex: number;
    lastIndex: number;
  } | null>(null);
  const wheelAccumRef = useRef(0);

  const safeSize = Number.isFinite(size) && size > 0 ? size : 136;
  const count = detents.length;
  const foundIndex = detents.findIndex((d) => d.value === value);
  const currentIndex = foundIndex >= 0 ? foundIndex : 0;
  const currentDetent = detents[currentIndex];
  const angle = detentAngleForIndex(currentIndex, count);
  const accentColor = TONE_ACCENT_COLOR[accentTone];

  const detentsRef = useRef(detents);
  const currentIndexRef = useRef(currentIndex);
  const onChangeRef = useRef(onChange);
  detentsRef.current = detents;
  currentIndexRef.current = currentIndex;
  onChangeRef.current = onChange;

  const stepTo = (targetIndex: number) => {
    const latestDetents = detentsRef.current;
    const latestCount = latestDetents.length;
    if (latestCount === 0 || !Number.isFinite(targetIndex)) return;
    const clamped = Math.min(latestCount - 1, Math.max(0, targetIndex));
    if (clamped !== currentIndexRef.current) {
      onChangeRef.current(latestDetents[clamped].value);
    }
  };

  useEffect(() => {
    const el = dialRef.current;
    if (!el || typeof el.addEventListener !== "function") return;

    const handleWheel = (event: WheelEvent) => {
      if (detentsRef.current.length === 0 || !Number.isFinite(event.deltaY) || event.deltaY === 0) {
        return;
      }
      event.preventDefault();

      if (
        (wheelAccumRef.current > 0 && event.deltaY < 0) ||
        (wheelAccumRef.current < 0 && event.deltaY > 0)
      ) {
        wheelAccumRef.current = 0;
      }

      if (Math.abs(event.deltaY) >= WHEEL_STEP_PX) {
        wheelAccumRef.current = 0;
        stepTo(currentIndexRef.current + (event.deltaY < 0 ? 1 : -1));
        return;
      }

      wheelAccumRef.current += event.deltaY;
      if (Math.abs(wheelAccumRef.current) >= WHEEL_STEP_PX) {
        const direction = wheelAccumRef.current < 0 ? 1 : -1;
        wheelAccumRef.current = 0;
        stepTo(currentIndexRef.current + direction);
      }
    };

    el.addEventListener("wheel", handleWheel, { passive: false });
    return () => {
      el.removeEventListener?.("wheel", handleWheel);
    };
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (count === 0) return;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault?.();
      stepTo(currentIndex + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault?.();
      stepTo(currentIndex - 1);
    } else if (event.key === "Home") {
      event.preventDefault?.();
      stepTo(0);
    } else if (event.key === "End") {
      event.preventDefault?.();
      stepTo(count - 1);
    }
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (count === 0) return;
    if (event.isPrimary === false) return;
    if (typeof event.button === "number" && event.button !== 0) return;
    if (!Number.isFinite(event.clientY)) return;

    try {
      event.currentTarget?.setPointerCapture?.(event.pointerId);
    } catch {
      // Ignore environments without pointer capture support.
    }
    dragRef.current = {
      pointerId: event.pointerId,
      startY: event.clientY,
      startIndex: currentIndex,
      lastIndex: currentIndex,
    };
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    if (!Number.isFinite(event.clientY)) return;

    const steps = Math.round((drag.startY - event.clientY) / DRAG_STEP_PX);
    const next = Math.min(count - 1, Math.max(0, drag.startIndex + steps));
    if (next !== drag.lastIndex) {
      drag.lastIndex = next;
      stepTo(next);
    }
  };

  const handlePointerRelease = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    dragRef.current = null;

    try {
      if (event.currentTarget?.hasPointerCapture?.(event.pointerId)) {
        event.currentTarget.releasePointerCapture?.(event.pointerId);
      }
    } catch {
      // Ignore if pointer capture was already released.
    }
  };

  const trackArc = describeArc(DIAL_CENTER, DIAL_CENTER, ARC_RADIUS, MIN_ANGLE, MAX_ANGLE);
  const activeArc =
    count > 0 && angle > MIN_ANGLE
      ? describeArc(DIAL_CENTER, DIAL_CENTER, ARC_RADIUS, MIN_ANGLE, angle)
      : null;

  return (
    <div className={`cp-knob cp-knob--${accentTone}`} data-tone={accentTone}>
      <div className="cp-knob-header">
        <span className="cp-knob-title">{title}</span>
        <span className="cp-knob-value cp-tabular">{currentDetent?.label ?? ""}</span>
      </div>

      <div
        ref={dialRef}
        role="slider"
        tabIndex={0}
        aria-label={title}
        aria-valuemin={0}
        aria-valuemax={Math.max(0, count - 1)}
        aria-valuenow={currentIndex}
        aria-valuetext={currentDetent?.label}
        className="cp-knob-dial"
        style={{ width: safeSize, height: safeSize, touchAction: "none", userSelect: "none" }}
        onKeyDown={handleKeyDown}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerRelease}
        onPointerCancel={handlePointerRelease}
        onLostPointerCapture={handlePointerRelease}
      >
        <svg viewBox="0 0 140 140" width={safeSize} height={safeSize} aria-hidden="true">
          <defs>
            <radialGradient id={capGradId} cx="42%" cy="34%" r="68%">
              <stop offset="0%" stopColor="rgba(255, 255, 255, 0.22)" />
              <stop offset="55%" stopColor="rgba(120, 122, 145, 0.14)" />
              <stop offset="100%" stopColor="rgba(16, 16, 24, 0.36)" />
            </radialGradient>
          </defs>

          <g className="cp-knob-ticks">
            {Array.from({ length: TICK_COUNT }, (_, idx) => {
              const tickAngle = MIN_ANGLE + (idx / (TICK_COUNT - 1)) * (MAX_ANGLE - MIN_ANGLE);
              const isMajor = idx % 6 === 0;
              const isActive = count > 0 && tickAngle <= angle + 0.5;
              const innerR = isMajor ? 61 : 63;
              const outerR = 67;
              const p1 = polarPoint(DIAL_CENTER, DIAL_CENTER, innerR, tickAngle);
              const p2 = polarPoint(DIAL_CENTER, DIAL_CENTER, outerR, tickAngle);
              return (
                <line
                  key={idx}
                  x1={p1.x}
                  y1={p1.y}
                  x2={p2.x}
                  y2={p2.y}
                  className={`cp-knob-tick${isMajor ? " is-major" : ""}${isActive ? " is-active" : ""}`}
                  stroke={isActive ? accentColor : undefined}
                />
              );
            })}
          </g>

          <path className="cp-knob-track-arc" d={trackArc} fill="none" />
          {activeArc ? (
            <path className="cp-knob-active-arc" d={activeArc} fill="none" stroke={accentColor} />
          ) : null}

          <circle className="cp-knob-cap-shadow" cx={DIAL_CENTER} cy={DIAL_CENTER + 2} r={42} />
          <circle
            className="cp-knob-cap"
            cx={DIAL_CENTER}
            cy={DIAL_CENTER}
            r={41}
            fill={`url(#${capGradId})`}
          />
          <circle className="cp-knob-rim" cx={DIAL_CENTER} cy={DIAL_CENTER} r={40.5} fill="none" />

          <g transform={`rotate(${angle} ${DIAL_CENTER} ${DIAL_CENTER})`}>
            <circle
              className="cp-knob-pointer"
              cx={DIAL_CENTER}
              cy={DIAL_CENTER - 29}
              r={3.5}
              fill={accentColor}
            />
          </g>
        </svg>
      </div>

      <div className="cp-knob-detents">
        {detents.map((detent, index) => {
          const isActive = count > 0 && index === currentIndex;
          return (
            <button
              key={String(detent.value)}
              type="button"
              className={`cp-knob-detent cp-knob-detent-btn${isActive ? " is-active" : ""}`}
              aria-pressed={isActive}
              aria-label={
                detent.shortLabel && detent.shortLabel !== detent.label ? detent.label : undefined
              }
              onClick={() => {
                if (detent.value !== value) {
                  onChange(detent.value);
                }
              }}
            >
              {detent.shortLabel ?? detent.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

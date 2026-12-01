import { type KeyboardEvent, type PointerEvent, useEffect, useId, useRef, useState } from "react";
import { Icon } from "./Icon";
import { triggerTactile, useTactileSoundPreference } from "./tactileFeedback";

export interface KnobDetent<T extends string | number> {
  value: T;
  label: string;
  shortLabel?: string;
  /** Optional explicit gear step index in [0, precisionSteps - 1] when detents do not span the full range evenly. */
  step?: number;
}

type RotaryKnobProps<T extends string | number> = {
  title: string;
  value: T;
  detents: readonly KnobDetent<T>[];
  onChange: (value: T) => void;
  size?: number;
  accentTone?: "indigo" | "amber" | "emerald";
  /**
   * When provided (> detents.length), enables precision micro-gear stepping across the 270deg arc
   * (e.g. 25 teeth) while mapping cleanly onto the backend major detents with magnetic snap feedback.
   */
  precisionSteps?: number;
  /** Controlled fine step index in [0, precisionSteps - 1]. */
  fineStep?: number;
  /** Callback invoked on every micro-gear tooth advance when precisionSteps is active. */
  onFineStepChange?: (step: number, detentValue: T) => void;
  /** Custom readout formatter for precision gear mode (e.g. "真实 · 54%"). */
  formatValue?: (detent: KnobDetent<T>, step: number, totalSteps: number) => string;
  /** Shows a compact mute/unmute toggle in the knob header (default true in precision mode). */
  showSoundToggle?: boolean;
  /** Localized accessible label for muting tactile ticks. */
  muteSoundLabel?: string;
  /** Localized accessible label for enabling tactile ticks. */
  enableSoundLabel?: string;
};

const TICK_COUNT = 25;
const KNURL_COUNT = 36;
const MIN_ANGLE = -135;
const MAX_ANGLE = 135;
const DIAL_CENTER = 70;
const ARC_RADIUS = 56;
const DRAG_STEP_PX = 22;
const PRECISION_DRAG_STEP_PX = 9;
const WHEEL_STEP_PX = 24;
const PRECISION_WHEEL_STEP_PX = 16;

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

/** Anchor micro-gear step for a major detent index. */
export function anchorStepForDetent(
  detentIndex: number,
  detentCount: number,
  totalSteps: number,
): number {
  if (totalSteps <= 1 || detentCount <= 1) return 0;
  const clamped = Math.min(detentCount - 1, Math.max(0, detentIndex));
  return Math.round((clamped / (detentCount - 1)) * (totalSteps - 1));
}

/** Maps a fine gear step in [0, totalSteps - 1] onto its owning major detent index. */
export function detentIndexForGearStep(
  step: number,
  totalSteps: number,
  detentCount: number,
): number {
  if (detentCount <= 1 || totalSteps <= 1) return 0;
  const clamped = Math.min(totalSteps - 1, Math.max(0, Math.round(step)));
  const ratio = clamped / (totalSteps - 1);
  return Math.min(detentCount - 1, Math.max(0, Math.round(ratio * (detentCount - 1))));
}

function hasExplicitAnchors<T extends string | number>(detents: readonly KnobDetent<T>[]): boolean {
  return detents.some((d) => typeof d.step === "number" && Number.isFinite(d.step));
}

function resolveAnchorStep<T extends string | number>(
  detents: readonly KnobDetent<T>[],
  detentIndex: number,
  totalSteps: number,
): number {
  if (totalSteps <= 1 || detents.length === 0) return 0;
  const clampedIdx = Math.min(detents.length - 1, Math.max(0, detentIndex));
  const explicit = detents[clampedIdx]?.step;
  if (typeof explicit === "number" && Number.isFinite(explicit)) {
    return Math.min(totalSteps - 1, Math.max(0, Math.round(explicit)));
  }
  return anchorStepForDetent(clampedIdx, detents.length, totalSteps);
}

function resolveDetentIndexForStep<T extends string | number>(
  detents: readonly KnobDetent<T>[],
  step: number,
  totalSteps: number,
): number {
  if (detents.length <= 1 || totalSteps <= 1) return 0;
  const clamped = Math.min(totalSteps - 1, Math.max(0, Math.round(step)));
  if (!hasExplicitAnchors(detents)) {
    return detentIndexForGearStep(clamped, totalSteps, detents.length);
  }
  let bestIdx = 0;
  let bestDist = Infinity;
  for (let i = 0; i < detents.length; i += 1) {
    const anchor = resolveAnchorStep(detents, i, totalSteps);
    const dist = Math.abs(clamped - anchor);
    if (dist < bestDist) {
      bestDist = dist;
      bestIdx = i;
    }
  }
  return bestIdx;
}

function adjacentAnchorStep<T extends string | number>(
  detents: readonly KnobDetent<T>[],
  activeStep: number,
  totalSteps: number,
  direction: 1 | -1,
): number {
  if (totalSteps <= 1) return 0;
  const anchors = detents
    .map((_, idx) => resolveAnchorStep(detents, idx, totalSteps))
    .sort((a, b) => a - b);
  if (direction > 0) {
    return anchors.find((step) => step > activeStep) ?? totalSteps - 1;
  }
  for (let i = anchors.length - 1; i >= 0; i -= 1) {
    if (anchors[i] < activeStep) {
      return anchors[i];
    }
  }
  return 0;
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

/**
 * Machined precision rotary knob supporting both direct detent mode and high-resolution
 * micro-gear stepping (e.g. 25 teeth) with magnetic major-tier snap, rotating knurled bezel,
 * micro-recoil, synthesized mechanical tick acoustics, and mobile haptics.
 */
export function RotaryKnob<T extends string | number>({
  title,
  value,
  detents,
  onChange,
  size = 136,
  accentTone = "indigo",
  precisionSteps,
  fineStep,
  onFineStepChange,
  formatValue,
  showSoundToggle,
  muteSoundLabel = "静音机械刻度声",
  enableSoundLabel = "开启机械刻度声",
}: RotaryKnobProps<T>) {
  const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const capGradId = `cp-knob-cap-${safeId}`;
  const dialRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    startX: number | null;
    startY: number;
    startStep: number;
    lastStep: number;
  } | null>(null);
  const wheelAccumRef = useRef(0);
  const recoilTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [motionState, setMotionState] = useState<"idle" | "tick" | "snap">("idle");
  const { soundEnabled, toggleSound } = useTactileSoundPreference();

  const safeSize = Number.isFinite(size) && size > 0 ? size : 136;
  const count = detents.length;
  const foundIndex = detents.findIndex((d) => d.value === value);
  const explicitAnchors = hasExplicitAnchors(detents);

  const isPrecision =
    count > 0 &&
    typeof precisionSteps === "number" &&
    Number.isFinite(precisionSteps) &&
    Math.round(precisionSteps) > Math.max(1, count);
  const totalSteps = isPrecision ? Math.round(precisionSteps) : count;
  const hasControlledFineStep = typeof fineStep === "number" && Number.isFinite(fineStep);

  const [internalStep, setInternalStep] = useState<number>(() => {
    const initialIdx = foundIndex >= 0 ? foundIndex : 0;
    return isPrecision ? resolveAnchorStep(detents, initialIdx, totalSteps) : initialIdx;
  });

  // Keep internal fine step synchronized when parent switches major detent externally.
  useEffect(() => {
    const targetIdx = foundIndex >= 0 ? foundIndex : 0;
    if (!isPrecision) {
      setInternalStep(targetIdx);
      return;
    }
    if (hasControlledFineStep) {
      return;
    }
    setInternalStep((prev) => {
      const mapped = resolveDetentIndexForStep(detents, prev, totalSteps);
      return mapped === targetIdx ? prev : resolveAnchorStep(detents, targetIdx, totalSteps);
    });
  }, [foundIndex, detents, totalSteps, isPrecision, hasControlledFineStep]);

  useEffect(() => {
    return () => {
      if (recoilTimerRef.current) clearTimeout(recoilTimerRef.current);
    };
  }, []);

  const activeStep = isPrecision
    ? hasControlledFineStep
      ? Math.min(totalSteps - 1, Math.max(0, Math.round(fineStep)))
      : Math.min(totalSteps - 1, Math.max(0, internalStep))
    : foundIndex >= 0
      ? foundIndex
      : 0;

  const currentDetentIndex =
    foundIndex >= 0
      ? foundIndex
      : isPrecision
        ? resolveDetentIndexForStep(detents, activeStep, totalSteps)
        : 0;
  const activeDetentIndex =
    foundIndex >= 0 ? foundIndex : isPrecision && hasControlledFineStep ? -1 : 0;
  const currentDetent = detents[currentDetentIndex];

  const angle = detentAngleForIndex(activeStep, totalSteps);
  const accentColor = TONE_ACCENT_COLOR[accentTone];

  const stateRef = useRef({
    detents,
    count,
    totalSteps,
    isPrecision,
    explicitAnchors,
    activeStep,
    currentDetentIndex,
    onChange,
    onFineStepChange,
    hasControlledFineStep,
  });
  stateRef.current = {
    detents,
    count,
    totalSteps,
    isPrecision,
    explicitAnchors,
    activeStep,
    currentDetentIndex,
    onChange,
    onFineStepChange,
    hasControlledFineStep,
  };

  const triggerRecoil = (kind: "tick" | "snap") => {
    setMotionState(kind);
    if (recoilTimerRef.current) clearTimeout(recoilTimerRef.current);
    recoilTimerRef.current = setTimeout(() => setMotionState("idle"), kind === "snap" ? 180 : 100);
  };

  const stepTo = (targetStep: number) => {
    const s = stateRef.current;
    if (s.totalSteps === 0 || s.count === 0 || !Number.isFinite(targetStep)) return;
    const clamped = Math.min(s.totalSteps - 1, Math.max(0, Math.round(targetStep)));
    if (clamped === s.activeStep) return;

    if (!s.isPrecision) {
      triggerTactile("detent");
      triggerRecoil("snap");
      s.onChange(s.detents[clamped].value);
      return;
    }

    const prevDetentIdx = resolveDetentIndexForStep(s.detents, s.activeStep, s.totalSteps);
    const nextDetentIdx = resolveDetentIndexForStep(s.detents, clamped, s.totalSteps);
    const isMajorAnchor = s.detents.some(
      (_, idx) => resolveAnchorStep(s.detents, idx, s.totalSteps) === clamped,
    );
    const crossedMajor = s.explicitAnchors
      ? isMajorAnchor
      : nextDetentIdx !== prevDetentIdx || isMajorAnchor;

    if (!s.hasControlledFineStep) {
      setInternalStep(clamped);
    }

    triggerTactile(crossedMajor ? "detent" : "tick");
    triggerRecoil(crossedMajor ? "snap" : "tick");

    const nextDetentValue = s.detents[nextDetentIdx].value;
    s.onFineStepChange?.(clamped, nextDetentValue);
    if (nextDetentIdx !== s.currentDetentIndex) {
      s.onChange(nextDetentValue);
    }
  };

  const stepToRef = useRef(stepTo);
  stepToRef.current = stepTo;

  useEffect(() => {
    const el = dialRef.current;
    if (!el || typeof el.addEventListener !== "function") return;

    const handleWheel = (event: WheelEvent) => {
      const s = stateRef.current;
      if (s.totalSteps === 0 || !Number.isFinite(event.deltaY) || event.deltaY === 0) {
        return;
      }
      event.preventDefault();

      const threshold = s.isPrecision ? PRECISION_WHEEL_STEP_PX : WHEEL_STEP_PX;

      if (
        (wheelAccumRef.current > 0 && event.deltaY < 0) ||
        (wheelAccumRef.current < 0 && event.deltaY > 0)
      ) {
        wheelAccumRef.current = 0;
      }

      if (Math.abs(event.deltaY) >= threshold) {
        wheelAccumRef.current = 0;
        stepToRef.current(s.activeStep + (event.deltaY < 0 ? 1 : -1));
        return;
      }

      wheelAccumRef.current += event.deltaY;
      if (Math.abs(wheelAccumRef.current) >= threshold) {
        const direction = wheelAccumRef.current < 0 ? 1 : -1;
        wheelAccumRef.current = 0;
        stepToRef.current(s.activeStep + direction);
      }
    };

    el.addEventListener("wheel", handleWheel, { passive: false });
    return () => {
      el.removeEventListener?.("wheel", handleWheel);
    };
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (totalSteps === 0) return;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault?.();
      stepTo(activeStep + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault?.();
      stepTo(activeStep - 1);
    } else if (event.key === "PageUp" && isPrecision) {
      event.preventDefault?.();
      stepTo(adjacentAnchorStep(detents, activeStep, totalSteps, 1));
    } else if (event.key === "PageDown" && isPrecision) {
      event.preventDefault?.();
      stepTo(adjacentAnchorStep(detents, activeStep, totalSteps, -1));
    } else if (event.key === "Home") {
      event.preventDefault?.();
      stepTo(0);
    } else if (event.key === "End") {
      event.preventDefault?.();
      stepTo(totalSteps - 1);
    }
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (totalSteps === 0) return;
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
      startX: Number.isFinite(event.clientX) ? event.clientX : null,
      startY: event.clientY,
      startStep: activeStep,
      lastStep: activeStep,
    };
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    if (!Number.isFinite(event.clientY)) return;

    const pxPerStep = isPrecision ? PRECISION_DRAG_STEP_PX : DRAG_STEP_PX;
    const dy = drag.startY - event.clientY;
    const dx =
      drag.startX !== null && Number.isFinite(event.clientX) ? event.clientX - drag.startX : 0;
    const steps = Math.round((dy + dx) / pxPerStep);
    const next = Math.min(totalSteps - 1, Math.max(0, drag.startStep + steps));
    if (next !== drag.lastStep) {
      drag.lastStep = next;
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
    totalSteps > 0 && angle > MIN_ANGLE
      ? describeArc(DIAL_CENTER, DIAL_CENTER, ARC_RADIUS, MIN_ANGLE, angle)
      : null;

  const displayLabel = currentDetent
    ? formatValue
      ? formatValue(currentDetent, activeStep, totalSteps)
      : currentDetent.label
    : "";

  const renderSoundBtn = showSoundToggle ?? isPrecision;

  return (
    <div
      className={`cp-knob cp-knob--${accentTone}${isPrecision ? " cp-knob--precision" : ""}${motionState === "tick" ? " is-ticking" : ""}${motionState === "snap" ? " is-snapping" : ""}`}
      data-tone={accentTone}
      data-precision={isPrecision ? String(totalSteps) : undefined}
    >
      <div className="cp-knob-header">
        <span className="cp-knob-title">{title}</span>
        <span className="cp-knob-header-right">
          <span className="cp-knob-value cp-tabular">{displayLabel}</span>
          {renderSoundBtn ? (
            <button
              type="button"
              className={`cp-knob-sound-btn${soundEnabled ? " is-on" : ""}`}
              aria-pressed={soundEnabled}
              aria-label={soundEnabled ? muteSoundLabel : enableSoundLabel}
              title={soundEnabled ? muteSoundLabel : enableSoundLabel}
              onClick={toggleSound}
            >
              <Icon name={soundEnabled ? "volume" : "volume-off"} size={13} />
            </button>
          ) : null}
        </span>
      </div>

      <div
        ref={dialRef}
        role="slider"
        tabIndex={0}
        aria-label={title}
        aria-valuemin={0}
        aria-valuemax={Math.max(0, totalSteps - 1)}
        aria-valuenow={activeStep}
        aria-valuetext={displayLabel}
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
              <stop offset="0%" stopColor="rgba(255, 255, 255, 0.24)" />
              <stop offset="55%" stopColor="rgba(120, 122, 145, 0.14)" />
              <stop offset="100%" stopColor="rgba(16, 16, 24, 0.38)" />
            </radialGradient>
          </defs>

          <g className="cp-knob-ticks">
            {Array.from({ length: TICK_COUNT }, (_, idx) => {
              const tickAngle = MIN_ANGLE + (idx / (TICK_COUNT - 1)) * (MAX_ANGLE - MIN_ANGLE);
              const isMajor = idx % 6 === 0;
              const isActive = totalSteps > 0 && tickAngle <= angle + 0.5;
              const innerR = isMajor ? 60.5 : 63;
              const outerR = 67.5;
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

          <circle className="cp-knob-cap-shadow" cx={DIAL_CENTER} cy={DIAL_CENTER + 2} r={43} />
          <circle
            className="cp-knob-cap"
            cx={DIAL_CENTER}
            cy={DIAL_CENTER}
            r={41.5}
            fill={`url(#${capGradId})`}
          />
          <circle className="cp-knob-rim" cx={DIAL_CENTER} cy={DIAL_CENTER} r={40.5} fill="none" />

          <g className="cp-knob-rotor" transform={`rotate(${angle} ${DIAL_CENTER} ${DIAL_CENTER})`}>
            {Array.from({ length: KNURL_COUNT }, (_, kIdx) => {
              const kAngle = (kIdx / KNURL_COUNT) * 360;
              const p1 = polarPoint(DIAL_CENTER, DIAL_CENTER, 37.5, kAngle);
              const p2 = polarPoint(DIAL_CENTER, DIAL_CENTER, 40.2, kAngle);
              return (
                <line
                  key={kIdx}
                  x1={p1.x}
                  y1={p1.y}
                  x2={p2.x}
                  y2={p2.y}
                  className="cp-knob-knurl"
                />
              );
            })}
            <circle
              className="cp-knob-inner-ring"
              cx={DIAL_CENTER}
              cy={DIAL_CENTER}
              r={33}
              fill="none"
            />
            <circle
              className="cp-knob-pointer"
              cx={DIAL_CENTER}
              cy={DIAL_CENTER - 27}
              r={3.6}
              fill={accentColor}
            />
          </g>
        </svg>
      </div>

      <div className="cp-knob-detents">
        {detents.map((detent, index) => {
          const isActive = count > 0 && index === activeDetentIndex;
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
                if (isPrecision) {
                  const anchor = resolveAnchorStep(detents, index, totalSteps);
                  if (anchor !== activeStep || detent.value !== value) {
                    if (!hasControlledFineStep) {
                      setInternalStep(anchor);
                    }
                    triggerTactile("detent");
                    triggerRecoil("snap");
                    onFineStepChange?.(anchor, detent.value);
                    if (detent.value !== value) {
                      onChange(detent.value);
                    }
                  }
                } else if (detent.value !== value) {
                  triggerTactile("detent");
                  triggerRecoil("snap");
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

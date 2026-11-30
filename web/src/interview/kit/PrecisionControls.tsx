import { type KeyboardEvent, type PointerEvent, useEffect, useId, useRef, useState } from "react";
import { prefersReducedMotion, triggerTactile } from "./tactileFeedback";

type PrecisionStepperProps = {
  label: string;
  value: number;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  onChange: (value: number) => void;
  disabled?: boolean;
  accentTone?: "indigo" | "amber" | "emerald";
};

const STEPPER_WHEEL_PX = 20;
const STEPPER_DRAG_PX = 14;

/** Precision thumbwheel stepper with scroll/drag gear teeth and tactile tick feedback. */
export function PrecisionStepper({
  label,
  value,
  min = 0,
  max = 20,
  step = 1,
  unit,
  onChange,
  disabled = false,
  accentTone = "indigo",
}: PrecisionStepperProps) {
  const wheelRef = useRef<HTMLDivElement | null>(null);
  const wheelAccumRef = useRef(0);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startVal: number;
    lastVal: number;
  } | null>(null);
  const [pulse, setPulse] = useState(false);
  const pulseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const safeStep = Number.isFinite(step) && step > 0 ? step : 1;
  const safeMin = Number.isFinite(min) ? min : 0;
  const safeMax = Number.isFinite(max) && max >= safeMin ? max : safeMin;
  const safeValue = Number.isFinite(value)
    ? Math.min(
        safeMax,
        Math.max(safeMin, Math.round((value - safeMin) / safeStep) * safeStep + safeMin),
      )
    : safeMin;

  const stateRef = useRef({ safeValue, safeMin, safeMax, safeStep, disabled, onChange });
  stateRef.current = { safeValue, safeMin, safeMax, safeStep, disabled, onChange };

  const flashPulse = () => {
    if (prefersReducedMotion()) return;
    setPulse(true);
    if (pulseTimerRef.current) clearTimeout(pulseTimerRef.current);
    pulseTimerRef.current = setTimeout(() => setPulse(false), 120);
  };

  useEffect(() => {
    return () => {
      if (pulseTimerRef.current) clearTimeout(pulseTimerRef.current);
    };
  }, []);

  const commit = (rawTarget: number) => {
    const s = stateRef.current;
    if (s.disabled || !Number.isFinite(rawTarget)) return;
    const snapped = Math.round((rawTarget - s.safeMin) / s.safeStep) * s.safeStep + s.safeMin;
    const clamped = Math.min(s.safeMax, Math.max(s.safeMin, Number(snapped.toFixed(4))));
    if (clamped !== s.safeValue) {
      const hitBoundary = clamped === s.safeMin || clamped === s.safeMax || clamped % 5 === 0;
      triggerTactile(hitBoundary ? "detent" : "tick");
      flashPulse();
      s.onChange(clamped);
    }
  };

  const commitRef = useRef(commit);
  commitRef.current = commit;

  useEffect(() => {
    const el = wheelRef.current;
    if (!el || typeof el.addEventListener !== "function") return;
    const handleWheel = (event: WheelEvent) => {
      if (stateRef.current.disabled || !Number.isFinite(event.deltaY) || event.deltaY === 0) return;
      event.preventDefault();
      if (
        (wheelAccumRef.current > 0 && event.deltaY < 0) ||
        (wheelAccumRef.current < 0 && event.deltaY > 0)
      ) {
        wheelAccumRef.current = 0;
      }
      if (Math.abs(event.deltaY) >= STEPPER_WHEEL_PX) {
        wheelAccumRef.current = 0;
        const dir = event.deltaY < 0 ? 1 : -1;
        commitRef.current(stateRef.current.safeValue + dir * stateRef.current.safeStep);
        return;
      }
      wheelAccumRef.current += event.deltaY;
      if (Math.abs(wheelAccumRef.current) >= STEPPER_WHEEL_PX) {
        const dir = wheelAccumRef.current < 0 ? 1 : -1;
        wheelAccumRef.current = 0;
        commitRef.current(stateRef.current.safeValue + dir * stateRef.current.safeStep);
      }
    };
    el.addEventListener("wheel", handleWheel, { passive: false });
    return () => el.removeEventListener?.("wheel", handleWheel);
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    if (event.key === "ArrowUp" || event.key === "ArrowRight") {
      event.preventDefault?.();
      commit(safeValue + safeStep);
    } else if (event.key === "ArrowDown" || event.key === "ArrowLeft") {
      event.preventDefault?.();
      commit(safeValue - safeStep);
    } else if (event.key === "Home") {
      event.preventDefault?.();
      commit(safeMin);
    } else if (event.key === "End") {
      event.preventDefault?.();
      commit(safeMax);
    }
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (disabled || event.isPrimary === false) return;
    if (typeof event.button === "number" && event.button !== 0) return;
    if (!Number.isFinite(event.clientX)) return;
    try {
      event.currentTarget?.setPointerCapture?.(event.pointerId);
    } catch {
      // Ignore environments without pointer capture.
    }
    dragRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startVal: safeValue,
      lastVal: safeValue,
    };
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId || !Number.isFinite(event.clientX)) return;
    const steps = Math.round((event.clientX - drag.startX) / STEPPER_DRAG_PX);
    const next = Math.min(safeMax, Math.max(safeMin, drag.startVal + steps * safeStep));
    if (next !== drag.lastVal) {
      drag.lastVal = next;
      commit(next);
    }
  };

  const handlePointerEnd = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    dragRef.current = null;
    try {
      if (event.currentTarget?.hasPointerCapture?.(event.pointerId)) {
        event.currentTarget.releasePointerCapture?.(event.pointerId);
      }
    } catch {
      // Ignore release failures.
    }
  };

  const gearOffsetPx = -((safeValue - safeMin) / safeStep) * 6;

  return (
    <div
      className={`cp-stepper cp-stepper--${accentTone}${pulse ? " is-ticking" : ""}${disabled ? " is-disabled" : ""}`}
    >
      <button
        type="button"
        className="cp-stepper-btn"
        aria-label={`${label} -`}
        disabled={disabled || safeValue <= safeMin}
        onClick={() => commit(safeValue - safeStep)}
      >
        −
      </button>
      <div
        ref={wheelRef}
        role="spinbutton"
        tabIndex={disabled ? -1 : 0}
        aria-label={label}
        aria-valuemin={safeMin}
        aria-valuemax={safeMax}
        aria-valuenow={safeValue}
        aria-disabled={disabled || undefined}
        className="cp-stepper-drum"
        onKeyDown={handleKeyDown}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerEnd}
        onPointerCancel={handlePointerEnd}
        onLostPointerCapture={handlePointerEnd}
      >
        <span className="cp-stepper-value cp-tabular">
          {safeValue}
          {unit ? <small className="cp-stepper-unit">{unit}</small> : null}
        </span>
        <span
          aria-hidden="true"
          className="cp-stepper-teeth"
          style={{ backgroundPositionX: `${gearOffsetPx}px` }}
        />
      </div>
      <button
        type="button"
        className="cp-stepper-btn"
        aria-label={`${label} +`}
        disabled={disabled || safeValue >= safeMax}
        onClick={() => commit(safeValue + safeStep)}
      >
        +
      </button>
    </div>
  );
}

type VernierSliderProps = {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  majorEvery?: number;
  onChange: (value: number) => void;
  disabled?: boolean;
};

/** Precision vernier caliper slider with machined scale ticks, wheel/drag/key control, and detent clicks. */
export function VernierSlider({
  label,
  value,
  min,
  max,
  step = 1,
  unit = "",
  majorEvery = 5,
  onChange,
  disabled = false,
}: VernierSliderProps) {
  const labelId = useId();
  const trackRef = useRef<HTMLDivElement | null>(null);
  const wheelAccumRef = useRef(0);
  const draggingRef = useRef<number | null>(null);
  const [pulse, setPulse] = useState(false);
  const pulseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const safeMin = Number.isFinite(min) ? min : 0;
  const safeMax = Number.isFinite(max) && max > safeMin ? max : safeMin + 1;
  const safeStep = Number.isFinite(step) && step > 0 ? step : 1;
  const span = safeMax - safeMin;
  const clamped = Number.isFinite(value) ? Math.min(safeMax, Math.max(safeMin, value)) : safeMin;
  const ratio = span > 0 ? (clamped - safeMin) / span : 0;
  const totalSteps = Math.max(1, Math.round(span / safeStep));
  const tickCount = Math.min(31, Math.max(5, totalSteps + 1));

  const stateRef = useRef({ clamped, safeMin, safeMax, safeStep, disabled, majorEvery, onChange });
  stateRef.current = { clamped, safeMin, safeMax, safeStep, disabled, majorEvery, onChange };

  useEffect(() => {
    return () => {
      if (pulseTimerRef.current) clearTimeout(pulseTimerRef.current);
    };
  }, []);

  const commit = (raw: number) => {
    const s = stateRef.current;
    if (s.disabled || !Number.isFinite(raw)) return;
    const stepIndex = Math.round((raw - s.safeMin) / s.safeStep);
    const next = Math.min(
      s.safeMax,
      Math.max(s.safeMin, Number((s.safeMin + stepIndex * s.safeStep).toFixed(4))),
    );
    if (next !== s.clamped) {
      const isMajor =
        next === s.safeMin ||
        next === s.safeMax ||
        (s.majorEvery > 0 && stepIndex % s.majorEvery === 0);
      triggerTactile(isMajor ? "detent" : "tick");
      if (!prefersReducedMotion()) {
        setPulse(true);
        if (pulseTimerRef.current) clearTimeout(pulseTimerRef.current);
        pulseTimerRef.current = setTimeout(() => setPulse(false), 120);
      }
      s.onChange(next);
    }
  };

  const commitRef = useRef(commit);
  commitRef.current = commit;

  useEffect(() => {
    const el = trackRef.current;
    if (!el || typeof el.addEventListener !== "function") return;
    const VERNIER_WHEEL_PX = 18;
    const onWheel = (event: WheelEvent) => {
      if (stateRef.current.disabled || !Number.isFinite(event.deltaY) || event.deltaY === 0) return;
      event.preventDefault();
      if (
        (wheelAccumRef.current > 0 && event.deltaY < 0) ||
        (wheelAccumRef.current < 0 && event.deltaY > 0)
      ) {
        wheelAccumRef.current = 0;
      }
      if (Math.abs(event.deltaY) >= VERNIER_WHEEL_PX) {
        wheelAccumRef.current = 0;
        const dir = event.deltaY < 0 ? 1 : -1;
        commitRef.current(stateRef.current.clamped + dir * stateRef.current.safeStep);
        return;
      }
      wheelAccumRef.current += event.deltaY;
      if (Math.abs(wheelAccumRef.current) >= VERNIER_WHEEL_PX) {
        const dir = wheelAccumRef.current < 0 ? 1 : -1;
        wheelAccumRef.current = 0;
        commitRef.current(stateRef.current.clamped + dir * stateRef.current.safeStep);
      }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener?.("wheel", onWheel);
  }, []);

  const updateFromClientX = (clientX: number, target: HTMLElement | null) => {
    if (!target || typeof target.getBoundingClientRect !== "function") return;
    const rect = target.getBoundingClientRect();
    if (!rect.width) return;
    const nextRatio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    commit(safeMin + nextRatio * span);
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (disabled || event.isPrimary === false) return;
    if (typeof event.button === "number" && event.button !== 0) return;
    draggingRef.current = event.pointerId;
    try {
      event.currentTarget?.setPointerCapture?.(event.pointerId);
    } catch {
      // Ignore environments without pointer capture.
    }
    updateFromClientX(event.clientX, event.currentTarget);
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (draggingRef.current !== event.pointerId) return;
    updateFromClientX(event.clientX, event.currentTarget);
  };

  const handlePointerRelease = (event: PointerEvent<HTMLDivElement>) => {
    if (draggingRef.current !== event.pointerId) return;
    draggingRef.current = null;
    try {
      if (event.currentTarget?.hasPointerCapture?.(event.pointerId)) {
        event.currentTarget.releasePointerCapture?.(event.pointerId);
      }
    } catch {
      // Ignore release errors.
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault?.();
      commit(clamped + safeStep);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault?.();
      commit(clamped - safeStep);
    } else if (event.key === "Home") {
      event.preventDefault?.();
      commit(safeMin);
    } else if (event.key === "End") {
      event.preventDefault?.();
      commit(safeMax);
    }
  };

  return (
    <div className={`cp-vernier${pulse ? " is-ticking" : ""}${disabled ? " is-disabled" : ""}`}>
      <div className="cp-vernier-head">
        <span id={labelId} className="cp-vernier-label">
          {label}
        </span>
        <span className="cp-vernier-value cp-tabular">
          {clamped}
          {unit}
        </span>
      </div>
      <div
        ref={trackRef}
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-labelledby={labelId}
        aria-valuemin={safeMin}
        aria-valuemax={safeMax}
        aria-valuenow={clamped}
        aria-valuetext={`${clamped}${unit}`}
        aria-disabled={disabled || undefined}
        className="cp-vernier-track"
        onKeyDown={handleKeyDown}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerRelease}
        onPointerCancel={handlePointerRelease}
        onLostPointerCapture={handlePointerRelease}
      >
        <div className="cp-vernier-fill" style={{ width: `${(ratio * 100).toFixed(2)}%` }} />
        <div className="cp-vernier-ticks" aria-hidden="true">
          {Array.from({ length: tickCount }, (_, idx) => {
            const tickRatio = tickCount > 1 ? idx / (tickCount - 1) : 0;
            const isMajor = idx === 0 || idx === tickCount - 1 || idx % 5 === 0;
            const isActive = tickRatio <= ratio + 0.001;
            return (
              <span
                key={idx}
                className={`cp-vernier-tick${isMajor ? " is-major" : ""}${isActive ? " is-active" : ""}`}
              />
            );
          })}
        </div>
        <span
          aria-hidden="true"
          className="cp-vernier-carriage"
          style={{ left: `${(ratio * 100).toFixed(2)}%` }}
        />
      </div>
    </div>
  );
}

import { Component, type ErrorInfo, type ReactNode, useEffect, useId, useRef } from "react";
import { Icon } from "./Icon";
import { TactileButton } from "./TactileControls";

type AIThinkingOrbProps = {
  label?: string;
  size?: number;
};

/** Pulsing optical orb communicating active AI reasoning or retrieval. */
export function AIThinkingOrb({ label, size = 20 }: AIThinkingOrbProps) {
  const safeSize = Number.isFinite(size) && size > 0 ? size : 20;
  return (
    <span className="cp-ai-orb-wrap" role="status" aria-live="polite">
      <span
        className="cp-ai-orb"
        aria-hidden="true"
        style={{ width: safeSize, height: safeSize }}
      />
      {label ? <span className="cp-ai-orb-label">{label}</span> : null}
    </span>
  );
}

type LiveWaveformProps = {
  playing: boolean;
  bars?: number;
  ariaLabel?: string;
};

function waveformHeightPct(index: number): number {
  const wave = Math.abs(Math.sin((index + 1) * 0.72) * 0.65 + Math.cos((index + 1) * 0.37) * 0.35);
  return Math.min(96, Math.max(24, Math.round(26 + 68 * wave)));
}

/** Deterministic multi-bar audio waveform that animates smoothly while playing. */
export function LiveWaveform({
  playing,
  bars = 24,
  ariaLabel = "播客实时音频波形",
}: LiveWaveformProps) {
  const safeBars = Number.isFinite(bars) ? Math.min(48, Math.max(1, Math.round(bars))) : 24;
  return (
    <div
      className={`cp-waveform${playing ? " is-playing" : ""}`}
      role="img"
      aria-label={ariaLabel}
      data-playing={playing ? "true" : "false"}
    >
      {Array.from({ length: safeBars }, (_, index) => (
        <span
          key={index}
          data-wave-bar="true"
          className="cp-waveform-bar"
          style={{
            height: `${waveformHeightPct(index)}%`,
            animationDelay: `${(index % 8) * 90}ms`,
          }}
        />
      ))}
    </div>
  );
}

type SkeletonCardProps = {
  lines?: number;
};

/** Ceramic shimmer placeholder card for loading states. */
export function SkeletonCard({ lines = 3 }: SkeletonCardProps) {
  const safeLines = Number.isFinite(lines) ? Math.min(12, Math.max(1, Math.round(lines))) : 3;
  return (
    <div className="cp-skeleton-card" aria-busy="true">
      <div className="cp-skeleton-title" />
      {Array.from({ length: safeLines }, (_, index) => (
        <div
          key={index}
          data-skeleton-line="true"
          className="cp-skeleton-line"
          style={index === safeLines - 1 ? { width: "64%" } : undefined}
        />
      ))}
    </div>
  );
}

type ConfirmDialogProps = {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
};

/** Modal confirmation dialog with backdrop click and Escape-key dismissal. */
export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "确认",
  cancelLabel = "取消",
  danger = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const titleId = `cp-dialog-title-${safeId}`;
  const onCancelRef = useRef(onCancel);
  onCancelRef.current = onCancel;

  useEffect(() => {
    if (!open) return;
    if (typeof window === "undefined" || typeof window.addEventListener !== "function") return;

    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault?.();
        onCancelRef.current();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener?.("keydown", handleKeyDown);
    };
  }, [open]);

  if (!open) {
    return null;
  }

  return (
    <div className="cp-dialog-backdrop" onClick={onCancel}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="cp-dialog-panel"
        onClick={(event) => event.stopPropagation?.()}
      >
        <div className="cp-dialog-header">
          <h2 id={titleId} className="cp-dialog-title">
            {title}
          </h2>
          <button
            type="button"
            className="cp-dialog-close"
            aria-label={cancelLabel}
            onClick={onCancel}
          >
            <Icon name="close" size={16} />
          </button>
        </div>

        {description ? <p className="cp-dialog-desc">{description}</p> : null}

        <div className="cp-dialog-actions">
          <TactileButton variant="ghost" onClick={onCancel}>
            {cancelLabel}
          </TactileButton>
          <TactileButton variant={danger ? "danger" : "primary"} onClick={onConfirm}>
            {confirmLabel}
          </TactileButton>
        </div>
      </div>
    </div>
  );
}

type ErrorBoundaryProps = {
  children: ReactNode;
  title?: string;
  resetLabel?: string;
  onReset?: () => void;
};

type ErrorBoundaryState = {
  error: Error | null;
};

/** Resilient error boundary offering inline reset recovery without crashing the shell. */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Error state is surfaced via the inline recovery alert UI.
  }

  reset = () => {
    this.setState({ error: null });
    this.props.onReset?.();
  };

  render() {
    if (this.state.error) {
      const title = this.props.title ?? "当前视图遇到意外错误";
      const resetLabel = this.props.resetLabel ?? "重试";
      return (
        <div role="alert" className="cp-error-boundary">
          <span className="cp-error-boundary-icon" aria-hidden="true">
            <Icon name="alert" size={22} />
          </span>
          <div className="cp-error-boundary-body">
            <h3 className="cp-error-boundary-title">{title}</h3>
            {this.state.error.message ? (
              <p className="cp-error-boundary-message">{this.state.error.message}</p>
            ) : null}
          </div>
          <TactileButton variant="primary" size="sm" onClick={this.reset}>
            {resetLabel}
          </TactileButton>
        </div>
      );
    }

    return this.props.children;
  }
}

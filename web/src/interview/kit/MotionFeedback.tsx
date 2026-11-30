import { Component, type ErrorInfo, type ReactNode, useEffect, useId, useRef } from "react";
import { Icon } from "./Icon";
import { TactileButton } from "./TactileControls";

type AIThinkingOrbProps = {
  label?: string;
  size?: number;
  defaultAriaLabel?: string;
};

/** Pulsing optical orb communicating active AI reasoning or retrieval. */
export function AIThinkingOrb({
  label,
  size = 20,
  defaultAriaLabel = "思考中",
}: AIThinkingOrbProps) {
  const safeSize = Number.isFinite(size) && size > 0 ? size : 20;
  return (
    <span
      className="cp-ai-orb-wrap"
      role="status"
      aria-live="polite"
      aria-label={label ? undefined : defaultAriaLabel}
    >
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
  closeLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
};

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Modal confirmation dialog with focus trap, safe backdrop dismissal, and Escape handling. */
export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "确认",
  cancelLabel = "取消",
  closeLabel = "关闭",
  danger = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const titleId = `cp-dialog-title-${safeId}`;
  const descId = `cp-dialog-desc-${safeId}`;
  const panelRef = useRef<HTMLDivElement | null>(null);
  const backdropPointerDownRef = useRef(false);
  const onCancelRef = useRef(onCancel);
  onCancelRef.current = onCancel;

  useEffect(() => {
    if (!open) return;

    const prevFocused =
      typeof document !== "undefined"
        ? (document.activeElement as { focus?: () => void } | null)
        : null;
    const panel = panelRef.current;
    const focusables =
      panel && typeof panel.querySelectorAll === "function"
        ? Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR))
        : [];
    if (focusables.length > 0) {
      focusables[0].focus?.();
    } else {
      panel?.focus?.();
    }

    const canListenWindow =
      typeof window !== "undefined" && typeof window.addEventListener === "function";

    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        if (event.defaultPrevented || event.isComposing) return;
        event.preventDefault?.();
        onCancelRef.current();
        return;
      }

      if (event.key === "Tab" && panel && typeof panel.querySelectorAll === "function") {
        const items = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
        if (items.length === 0) return;
        const first = items[0];
        const last = items[items.length - 1];
        const active = typeof document !== "undefined" ? document.activeElement : null;
        const insidePanel =
          active !== null &&
          (active === panel ||
            (typeof panel.contains === "function"
              ? panel.contains(active as Node)
              : items.includes(active as HTMLElement)));
        if (!insidePanel) {
          event.preventDefault?.();
          (event.shiftKey ? last : first).focus?.();
          return;
        }
        if (event.shiftKey) {
          if (active === first || active === panel) {
            event.preventDefault?.();
            last.focus?.();
          }
        } else if (active === last) {
          event.preventDefault?.();
          first.focus?.();
        }
      }
    };

    if (canListenWindow) {
      window.addEventListener("keydown", handleKeyDown);
    }

    return () => {
      if (canListenWindow) {
        window.removeEventListener?.("keydown", handleKeyDown);
      }
      prevFocused?.focus?.();
    };
  }, [open]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="cp-dialog-backdrop"
      onMouseDown={(event) => {
        backdropPointerDownRef.current = event.target === event.currentTarget;
      }}
      onClick={(event) => {
        const shouldClose = backdropPointerDownRef.current && event.target === event.currentTarget;
        backdropPointerDownRef.current = false;
        if (shouldClose) {
          onCancel();
        }
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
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
            aria-label={closeLabel}
            onClick={onCancel}
          >
            <Icon name="close" size={16} />
          </button>
        </div>

        {description ? (
          <p id={descId} className="cp-dialog-desc">
            {description}
          </p>
        ) : null}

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
  fallbackMessage?: string;
  onReset?: () => void;
};

type ErrorBoundaryState = {
  hasError: boolean;
  errorMessage: string;
  usedFallback: boolean;
};

function normalizeError(error: unknown): { errorMessage: string; usedFallback: boolean } {
  if (error instanceof Error) {
    return { errorMessage: error.message.trim(), usedFallback: false };
  }
  if (typeof error === "string") {
    return { errorMessage: error.trim(), usedFallback: false };
  }
  return { errorMessage: "", usedFallback: true };
}

/** Resilient error boundary offering inline reset recovery without crashing the shell. */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false, errorMessage: "", usedFallback: false };

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return { hasError: true, ...normalizeError(error) };
  }

  componentDidCatch(_error: unknown, _info: ErrorInfo) {
    // Error state is surfaced via the inline recovery alert UI.
  }

  reset = () => {
    this.setState({ hasError: false, errorMessage: "", usedFallback: false });
    this.props.onReset?.();
  };

  render() {
    if (this.state.hasError) {
      const title = this.props.title ?? "当前视图遇到意外错误";
      const resetLabel = this.props.resetLabel ?? "重试";
      const displayMessage = this.state.usedFallback
        ? (this.props.fallbackMessage ?? "未知错误")
        : this.state.errorMessage;
      return (
        <div role="alert" className="cp-error-boundary">
          <span className="cp-error-boundary-icon" aria-hidden="true">
            <Icon name="alert" size={22} />
          </span>
          <div className="cp-error-boundary-body">
            <h3 className="cp-error-boundary-title">{title}</h3>
            {displayMessage ? <p className="cp-error-boundary-message">{displayMessage}</p> : null}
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

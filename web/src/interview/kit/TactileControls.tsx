import { type ButtonHTMLAttributes, type KeyboardEvent, type ReactNode, useRef } from "react";

type KeycapProps = {
  children: ReactNode;
  className?: string;
  "aria-hidden"?: boolean | "true" | "false";
};

/** Physical keycap badge for keyboard shortcut hints. */
export function Keycap({ children, className = "", "aria-hidden": ariaHidden }: KeycapProps) {
  const classes = className ? `cp-keycap cp-tabular ${className}` : "cp-keycap cp-tabular";
  return (
    <kbd className={classes} aria-hidden={ariaHidden}>
      {children}
    </kbd>
  );
}

type TactileButtonVariant = "primary" | "secondary" | "ghost" | "danger";

interface TactileButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: TactileButtonVariant;
  size?: "sm" | "md";
  shortcut?: string;
  leadingIcon?: ReactNode;
}

/** Tactile hardware-inspired button with optional leading icon and keycap shortcut. */
export function TactileButton({
  variant = "secondary",
  size = "md",
  shortcut,
  leadingIcon,
  className = "",
  type = "button",
  "aria-keyshortcuts": ariaKeyShortcuts,
  children,
  ...rest
}: TactileButtonProps) {
  const classes = ["cp-btn", `cp-btn--${variant}`, `cp-btn--${size}`, className]
    .filter(Boolean)
    .join(" ");

  return (
    <button
      type={type}
      className={classes}
      aria-keyshortcuts={ariaKeyShortcuts ?? (shortcut || undefined)}
      {...rest}
    >
      {leadingIcon ? (
        <span className="cp-btn-icon" aria-hidden="true">
          {leadingIcon}
        </span>
      ) : null}
      {children != null ? <span>{children}</span> : null}
      {shortcut ? (
        <Keycap className="cp-btn-keycap" aria-hidden="true">
          {shortcut}
        </Keycap>
      ) : null}
    </button>
  );
}

type HardwareToggleProps = {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  disabled?: boolean;
  id?: string;
};

/** Machined toggle switch with LED indicator and sliding thumb. */
export function HardwareToggle({
  checked,
  onChange,
  label,
  disabled = false,
  id,
}: HardwareToggleProps) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      className={`cp-hw-toggle${checked ? " is-on" : ""}`}
      onClick={() => {
        if (!disabled) {
          onChange(!checked);
        }
      }}
    >
      <span className="cp-hw-toggle-track" aria-hidden="true">
        <span className="cp-hw-toggle-led" />
        <span className="cp-hw-toggle-thumb" />
      </span>
    </button>
  );
}

interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  badge?: string;
}

type LiquidSegmentedProps<T extends string> = {
  value: T;
  options: readonly SegmentedOption<T>[];
  onChange: (value: T) => void;
  ariaLabel: string;
  size?: "sm" | "md";
};

/** Liquid-pill segmented radio group with sliding thumb and roving keyboard navigation. */
export function LiquidSegmented<T extends string>({
  value,
  options,
  onChange,
  ariaLabel,
  size = "md",
}: LiquidSegmentedProps<T>) {
  const buttonRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const count = options.length;
  buttonRefs.current.length = count;

  const foundIndex = options.findIndex((opt) => opt.value === value);
  const activeIndex = foundIndex >= 0 ? foundIndex : 0;

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    if (count === 0) return;
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      nextIndex = (index + 1) % count;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      nextIndex = (index - 1 + count) % count;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = count - 1;
    }
    if (nextIndex === null) return;
    event.preventDefault?.();
    if (nextIndex !== index) {
      buttonRefs.current[nextIndex]?.focus?.();
    }
    const nextValue = options[nextIndex].value;
    if (nextValue !== value) {
      onChange(nextValue);
    }
  };

  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className={`cp-segmented cp-segmented--${size}`}
      style={count > 0 ? { gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` } : undefined}
    >
      {foundIndex >= 0 ? (
        <span
          aria-hidden="true"
          className="cp-segmented-thumb"
          style={{
            width: `calc((100% - var(--cp-segmented-pad, 4px) * 2) / ${count})`,
            transform: `translateX(${activeIndex * 100}%)`,
          }}
        />
      ) : null}
      {options.map((opt, index) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            ref={(el) => {
              buttonRefs.current[index] = el;
            }}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={index === activeIndex ? 0 : -1}
            className={`cp-segmented-option${selected ? " is-selected" : ""}`}
            onClick={() => {
              if (opt.value !== value) {
                onChange(opt.value);
              }
            }}
            onKeyDown={(e) => handleKeyDown(e, index)}
          >
            <span>{opt.label}</span>
            {opt.badge ? <span className="cp-segmented-badge cp-tabular">{opt.badge}</span> : null}
          </button>
        );
      })}
    </div>
  );
}

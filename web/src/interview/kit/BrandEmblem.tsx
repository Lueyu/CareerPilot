import { useId } from "react";

type BrandEmblemProps = {
  size?: number;
  className?: string;
};

/** Editorial Paper & Ink Compass Emblem — Warm Xuan-Paper & Dai-Qing/Cinnabar Calibration Mark. */
export function BrandEmblem({ size = 32, className }: BrandEmblemProps) {
  const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const gradId = `cp-brand-grad-${safeId}`;
  return (
    <svg
      data-testid="cp-brand-emblem"
      className={className}
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="4" y1="2" x2="32" y2="34" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#2A5568" />
          <stop offset="100%" stopColor="#1C1A17" />
        </linearGradient>
      </defs>
      <path
        d="M18 2.2C28.8 2.2 33.8 7.2 33.8 18C33.8 28.8 28.8 33.8 18 33.8C7.2 33.8 2.2 28.8 2.2 18C2.2 7.2 7.2 2.2 18 2.2Z"
        fill="var(--bg-surface, #FFFEFA)"
        stroke={`url(#${gradId})`}
        strokeWidth="1.75"
      />
      <path
        d="M18 5.5V9.2M18 26.8V30.5M5.5 18H9.2M26.8 18H30.5"
        stroke="var(--text-accent, #2A5568)"
        strokeWidth="1.45"
        strokeLinecap="round"
      />
      <polygon
        points="12.5,23.5 15.8,15.8 23.5,12.5 20.2,20.2"
        fill="var(--text-primary, #1C1A17)"
      />
      <circle cx="18" cy="18" r="2.35" fill="var(--text-seal, #A8382B)" />
    </svg>
  );
}

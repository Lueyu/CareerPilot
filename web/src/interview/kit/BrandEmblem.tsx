import { useId } from "react";

type BrandEmblemProps = {
  size?: number;
  className?: string;
};

/** Continuous-corner squircle brand mark with indigo gradient and navigation star. */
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
          <stop offset="0%" stopColor="#6560F0" />
          <stop offset="100%" stopColor="#433DC2" />
        </linearGradient>
      </defs>
      <path
        d="M18 1.5C29.4 1.5 34.5 6.6 34.5 18C34.5 29.4 29.4 34.5 18 34.5C6.6 34.5 1.5 29.4 1.5 18C1.5 6.6 6.6 1.5 18 1.5Z"
        fill={`url(#${gradId})`}
      />
      <path
        d="M5.5 11C7.6 5.2 11.4 2.5 18 2.5C24.6 2.5 28.4 5.2 30.5 11"
        stroke="rgba(255, 255, 255, 0.34)"
        strokeWidth="1"
        strokeLinecap="round"
      />
      <polygon
        points="18,7 20.8,15.2 29,18 20.8,20.8 18,29 15.2,20.8 7,18 15.2,15.2"
        fill="#FFFFFF"
      />
      <circle cx="18" cy="18" r="2.2" fill="#433DC2" />
    </svg>
  );
}

import type { ButtonHTMLAttributes } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  loading?: boolean;
  loadingLabel?: string;
  /** "deep" is the Deep Blue 48px action button of the auth screens. */
  variant?: "primary" | "deep";
}

const BASE =
  "inline-flex h-12 w-full items-center justify-center gap-2 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60";

const VARIANTS = {
  primary:
    "rounded-md bg-primary px-6 text-body font-semibold text-on-primary hover:bg-primary-hover",
  deep: "rounded-md bg-primary-hover px-5 text-[20px] leading-5 font-semibold text-on-primary hover:bg-ink",
} as const;

/** Class names for a link that must look like the deep action button. */
export const deepButtonClassName = `${BASE} ${VARIANTS.deep}`;

export function Button({
  loading = false,
  loadingLabel,
  disabled,
  children,
  className = "",
  type = "button",
  variant = "primary",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading}
      className={`${BASE} ${VARIANTS[variant]} ${className}`}
      {...rest}
    >
      {loading ? (
        <span
          aria-hidden="true"
          className="size-4 animate-spin rounded-pill border-2 border-on-primary border-t-transparent"
        />
      ) : null}
      {loading && loadingLabel ? loadingLabel : children}
    </button>
  );
}

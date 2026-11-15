import type { ButtonHTMLAttributes } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  loading?: boolean;
  loadingLabel?: string;
  /** "deep" is the Deep Blue action button of the auth screens. */
  variant?: "primary" | "deep";
}

const BASE =
  "inline-flex w-full items-center justify-center gap-2 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60";

const VARIANTS = {
  primary:
    "h-12 rounded-md bg-primary px-6 text-body font-semibold text-on-primary hover:bg-primary-hover",
  deep: "h-(--auth-btn-h) rounded-(--auth-btn-radius) bg-primary-hover px-5 text-auth-action text-on-primary hover:bg-ink",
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

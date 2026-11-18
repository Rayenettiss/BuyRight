import Link from "next/link";
import type { ReactNode } from "react";

import { PRIMARY_LINK, SECONDARY_LINK } from "@/components/app/PageContainer";

/** Centered message card: title, text and up to two actions. */
export function MessageCard({
  title,
  children,
  primary,
  secondary,
}: {
  title: string;
  children?: ReactNode;
  primary?: { label: string; href?: string; onClick?: () => void };
  secondary?: { label: string; href: string };
}) {
  return (
    <section className="flex flex-col items-center gap-2 rounded-lg border border-line bg-surface px-6 py-10 text-center shadow-card">
      <h2 className="font-display text-heading-3 text-ink">{title}</h2>
      {children ? <p className="max-w-lg text-body text-muted">{children}</p> : null}
      {primary || secondary ? (
        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          {primary?.href ? (
            <Link href={primary.href} className={PRIMARY_LINK}>
              {primary.label}
            </Link>
          ) : primary ? (
            <button type="button" onClick={primary.onClick} className={PRIMARY_LINK}>
              {primary.label}
            </button>
          ) : null}
          {secondary ? (
            <Link href={secondary.href} className={SECONDARY_LINK}>
              {secondary.label}
            </Link>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

/** Small inline error with a retry. */
export function InlineError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-md border border-ink bg-surface px-4 py-3 text-small font-medium text-ink">
      <span>{message}</span>
      <button type="button" onClick={onRetry} className="font-semibold text-primary underline">
        Try again
      </button>
    </div>
  );
}

/** Info banner (not an error): amber is reserved for verdicts, so it stays neutral blue. */
export function Banner({ children, action }: { children: ReactNode; action?: { label: string; href: string } }) {
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-selected px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-body text-ink">{children}</p>
      {action ? (
        <Link href={action.href} className="shrink-0 text-body font-semibold text-primary hover:underline">
          {action.label}
        </Link>
      ) : null}
    </div>
  );
}

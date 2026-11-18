import type { ReactNode } from "react";

/**
 * Wrapper of every page inside the app shell (dashboard, results, product,
 * scan, placeholders): same max width, side padding and vertical spacing.
 */
export function PageContainer({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-6 md:gap-8 md:px-8 md:py-8 ${className}`}>
      {children}
    </div>
  );
}

interface PageHeaderProps {
  title: string;
  description?: string;
  /** Buttons or links aligned to the right of the title. */
  actions?: ReactNode;
}

/** Page title block: the only h1 of the page, same style everywhere. */
export function PageHeader({ title, description, actions }: PageHeaderProps) {
  return (
    <header className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="flex min-w-0 flex-col gap-1">
        <h1 className="font-display text-heading-2 text-ink">{title}</h1>
        {description ? <p className="max-w-2xl text-body text-muted">{description}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-3">{actions}</div> : null}
    </header>
  );
}

/** Class names shared by links/buttons that look like buttons. */
export const PRIMARY_LINK =
  "inline-flex h-12 items-center justify-center gap-2 rounded-md bg-primary px-6 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";
export const SECONDARY_LINK =
  "inline-flex h-12 items-center justify-center gap-2 rounded-md border border-line bg-surface px-6 text-body font-semibold text-primary transition-colors hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

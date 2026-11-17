import type { VerdictStatus } from "@/types/products";

export const VERDICT_LABELS: Record<VerdictStatus, string> = {
  fits: "Dans votre budget",
  stretch: "Un effort",
  over: "Hors budget",
};

const VERDICT_STYLES: Record<VerdictStatus, string> = {
  fits: "bg-signal-fits-tint text-signal-fits",
  stretch: "bg-signal-stretch-tint text-signal-stretch",
  over: "bg-signal-over-tint text-signal-over",
};

interface VerdictBadgeProps {
  verdict: VerdictStatus | null;
  className?: string;
}

export function VerdictBadge({ verdict, className = "" }: VerdictBadgeProps) {
  const label = verdict === null ? "Aucun verdict disponible" : VERDICT_LABELS[verdict];
  const styles = verdict === null ? "bg-card text-muted" : VERDICT_STYLES[verdict];

  return (
    <span
      className={`inline-flex min-h-7 items-center gap-2 rounded-pill px-3 py-1 text-label ${styles} ${className}`}
      aria-label={`Verdict : ${label}`}
    >
      <span aria-hidden="true" className="size-2 rounded-pill bg-current" />
      {label}
    </span>
  );
}

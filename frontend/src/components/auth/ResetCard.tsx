import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowLeftIcon } from "@/components/ui/icons";

interface ResetCardProps {
  icon: ReactNode;
  title: string;
  description?: string;
  children?: ReactNode;
  /** Hide the "Return to login page" link (when the body already has one). */
  hideReturnLink?: boolean;
}

/** Small centered card of the password-reset screens (Figma 99:457, 99:500, 99:537). */
export function ResetCard({ icon, title, description, children, hideReturnLink }: ResetCardProps) {
  return (
    <section className="w-full max-w-(--auth-reset-w) rounded-(--auth-card-radius) bg-card px-(--auth-reset-px) py-(--auth-reset-py) shadow-card">
      <div className="mx-auto flex w-full max-w-(--auth-form-w) flex-col">
        <div
          aria-hidden="true"
          className="mb-(--auth-badge-mb) flex size-(--auth-badge) items-center justify-center self-center rounded-pill bg-badge text-selected [&>svg]:size-1/2"
        >
          {icon}
        </div>
        <div className="mb-(--auth-gap-sm) flex flex-col gap-(--auth-gap-xs)">
          <h1 className="font-display text-auth-wordmark text-ink">
            {title}
          </h1>
          {description ? <p className="text-auth-body text-ink-secondary">{description}</p> : null}
        </div>
        {children}
        {hideReturnLink ? null : <ReturnLink />}
      </div>
    </section>
  );
}

export function ReturnLink({ href = "/login", label = "Return to login page" }: { href?: string; label?: string }) {
  return (
    <Link
      href={href}
      className="mt-(--auth-gap) flex min-h-10 items-center justify-center gap-(--auth-check-gap) text-auth-body text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
    >
      <ArrowLeftIcon className="size-(--auth-icon-sm)" />
      {label}
    </Link>
  );
}

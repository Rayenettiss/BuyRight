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
    <section className="w-full max-w-[700px] rounded-[15px] bg-card px-[clamp(1.25rem,8vw,7.125rem)] py-[clamp(2rem,6dvh,3.125rem)] shadow-card">
      <div className="mx-auto flex w-full max-w-[471px] flex-col">
        <div
          aria-hidden="true"
          className="mb-[clamp(1.5rem,4dvh,2.8125rem)] flex size-16 items-center sm:size-20 justify-center self-center rounded-pill bg-badge text-selected"
        >
          {icon}
        </div>
        <div className="mb-4 flex flex-col gap-[5px]">
          <h1 className="font-display text-auth-wordmark text-ink">
            {title}
          </h1>
          {description ? <p className="text-body text-ink-secondary">{description}</p> : null}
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
      className="mt-(--gap-auth) flex items-center justify-center gap-[10px] text-body text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
    >
      <ArrowLeftIcon className="size-5" />
      {label}
    </Link>
  );
}

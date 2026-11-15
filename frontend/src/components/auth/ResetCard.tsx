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
    <section className="w-full max-w-[700px] rounded-[15px] bg-card px-5 py-[50px] shadow-card sm:px-[114px]">
      <div className="mx-auto flex w-full max-w-[471px] flex-col">
        <div
          aria-hidden="true"
          className="mb-[45px] flex size-20 items-center justify-center self-center rounded-pill bg-badge text-selected"
        >
          {icon}
        </div>
        <div className="mb-4 flex flex-col gap-[5px]">
          <h1 className="font-display text-[32px] leading-9 font-bold tracking-[-0.8px] text-ink sm:text-heading-1">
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
      className="mt-[25px] flex items-center justify-center gap-[10px] text-body text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
    >
      <ArrowLeftIcon className="size-5" />
      {label}
    </Link>
  );
}

import type { ComponentType, SVGProps } from "react";

import {
  ArrowsUpDownIcon,
  CartIcon,
  CheckIcon,
  UserIcon,
  WalletIcon,
} from "@/components/ui/icons";

const ICONS: ComponentType<SVGProps<SVGSVGElement>>[] = [
  UserIcon,
  ArrowsUpDownIcon,
  WalletIcon,
  CartIcon,
];

interface StepperProps {
  labels: string[];
  activeIndex: number;
  isDone: (index: number) => boolean;
  /** When set, each step is a button that opens that screen. */
  onSelect?: (index: number) => void;
}

/** Four circles joined by lines: check when done, ring when current (Figma). */
export function Stepper({ labels, activeIndex, isDone, onSelect }: StepperProps) {
  return (
    <ol className="flex items-start" aria-label="Onboarding steps">
      {labels.map((label, index) => {
        const Icon = ICONS[index] ?? UserIcon;
        const active = index === activeIndex;
        const done = !active && isDone(index);

        return (
          <li
            key={label}
            aria-current={active ? "step" : undefined}
            className="relative flex flex-1 flex-col items-center gap-2"
          >
            {index > 0 ? (
              <span
                aria-hidden="true"
                className={`absolute top-5 right-[calc(50%+1.75rem)] left-[calc(-50%+1.75rem)] h-0.5 ${
                  isDone(index - 1) ? "bg-primary-hover" : "bg-muted"
                }`}
              />
            ) : null}

            {onSelect && !active ? (
              <button
                type="button"
                onClick={() => onSelect(index)}
                aria-label={`Go to ${label}${done ? " (completed)" : ""}`}
                className="flex flex-col items-center gap-2 rounded-md focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-focus"
              >
              <span
                className={`relative flex size-10 items-center justify-center rounded-pill text-on-primary ${
                  active
                    ? "bg-primary-hover ring-2 ring-primary-hover ring-offset-2 ring-offset-card"
                    : done
                      ? "bg-primary-hover"
                      : "bg-muted"
                }`}
              >
                {done ? <CheckIcon className="size-5" /> : <Icon className="size-5" />}
              </span>

              <span className="hidden text-center text-label text-ink uppercase sm:block">{label}</span>
              <span className="sr-only sm:hidden">
                {label}
                {done ? " (completed)" : ""}
              </span>
              </button>
            ) : (
              <>
              <span
                className={`relative flex size-10 items-center justify-center rounded-pill text-on-primary ${
                  active
                    ? "bg-primary-hover ring-2 ring-primary-hover ring-offset-2 ring-offset-card"
                    : done
                      ? "bg-primary-hover"
                      : "bg-muted"
                }`}
              >
                {done ? <CheckIcon className="size-5" /> : <Icon className="size-5" />}
              </span>

              <span className="hidden text-center text-label text-ink uppercase sm:block">{label}</span>
              <span className="sr-only sm:hidden">
                {label}
                {done ? " (completed)" : ""}
              </span>
              </>
            )}
          </li>
        );
      })}
    </ol>
  );
}
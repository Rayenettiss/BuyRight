import type {
  InputHTMLAttributes,
  ReactNode,
  Ref,
  SelectHTMLAttributes,
} from "react";

import { Button } from "@/components/ui/Button";
import { FormAlert } from "@/components/auth/FormAlert";
import { FIELD_CLASS, LABEL_CLASS } from "@/components/auth/TextField";
import { CheckIcon, ChevronDownIcon, PlusIcon, XIcon } from "@/components/ui/icons";

/* ---------- Page structure ---------- */

interface StepShellProps {
  title: string;
  subtitle: string;
  error?: string;
  aside?: ReactNode;
  children: ReactNode;
  footer: ReactNode;
}

/** Title + form on the left, side panel on the right (Figma), actions below. */
export function StepShell({ title, subtitle, error, aside, children, footer }: StepShellProps) {
  return (
    <div className="flex flex-col">
      {/* The step is as tall as its content: the page scrolls, never the card. */}
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] lg:gap-12">
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex flex-col gap-1">
            <h2 className="font-display text-heading-2 text-ink">{title}</h2>
            <p className="text-small text-muted">{subtitle}</p>
          </div>
          {error ? <FormAlert message={error} /> : null}
          {children}
        </div>
        {/* Desktop: the preview stays in view while a long form scrolls. */}
        {aside ? <aside className="flex min-w-0 flex-col gap-4 lg:sticky lg:top-6 lg:self-start lg:pt-12">{aside}</aside> : null}
      </div>
      {footer}
    </div>
  );
}

interface StepFooterProps {
  onBack?: () => void;
  onSkip?: () => void;
  submitting: boolean;
  continueLabel?: string;
}

/**
 * Back bottom-left; Skip for now + Continue bottom-right. Sticky: on a long step
 * the buttons stay at the bottom of the window, and sit at the end of the card
 * once the page is scrolled down to it. It spans the card's side padding.
 */
export function StepFooter({ onBack, onSkip, submitting, continueLabel = "Continue" }: StepFooterProps) {
  return (
    <div className="sm:sticky sm:bottom-0 sm:z-10 -mx-5 mt-6 flex shrink-0 flex-col-reverse gap-4 rounded-b-lg border-t border-line bg-card px-5 py-4 sm:-mx-10 sm:flex-row sm:items-center sm:justify-between sm:px-10 lg:-mx-14 lg:px-14 lg:py-5">
      <div>
        {onBack ? (
          <button
            type="button"
            onClick={onBack}
            disabled={submitting}
            className="h-10 w-full rounded-md border border-primary-hover px-8 text-small font-semibold text-primary-hover transition-colors hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:opacity-60 sm:w-auto"
          >
            Back
          </button>
        ) : null}
      </div>
      <div className="flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:gap-8">
        {onSkip ? (
          <button
            type="button"
            onClick={onSkip}
            disabled={submitting}
            className="h-10 text-small font-semibold text-primary-hover hover:underline disabled:opacity-60"
          >
            Skip for now
          </button>
        ) : null}
        <Button type="submit" variant="deep" loading={submitting} className="sm:w-auto sm:px-10">
          {continueLabel}
        </Button>
      </div>
    </div>
  );
}

interface EditFooterProps {
  submitting: boolean;
  dirty: boolean;
  onDiscard: () => void;
}

/** Settings page: Discard changes + Save changes, both off until something changed. */
export function EditFooter({ submitting, dirty, onDiscard }: EditFooterProps) {
  return (
    <div className="mt-6 flex shrink-0 flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-end sm:gap-6">
      <button
        type="button"
        onClick={onDiscard}
        disabled={submitting || !dirty}
        className="h-10 text-small font-semibold text-primary-hover hover:underline disabled:opacity-50 disabled:hover:no-underline"
      >
        Discard changes
      </button>
      <Button type="submit" variant="deep" loading={submitting} disabled={!dirty} className="sm:w-auto sm:px-10">
        Save changes
      </Button>
    </div>
  );
}

/** Loading / error placeholder while a step fetches its saved data. */
export function StepLoadState({ failed, onRetry }: { failed: boolean; onRetry: () => void }) {
  if (!failed) {
    return (
      <p className="py-16 text-center text-body text-muted" role="status">
        Loading your information…
      </p>
    );
  }

  return (
    <div className="flex flex-col items-start gap-4 py-10">
      <FormAlert message="We couldn't load your saved information." />
      <button
        type="button"
        onClick={onRetry}
        className="text-body font-semibold text-primary hover:underline"
      >
        Try again
      </button>
    </div>
  );
}

/* ---------- Text ---------- */

export function SectionLabel({ children, hint }: { children: ReactNode; hint?: string }) {
  return (
    <h3 className={`${LABEL_CLASS} font-semibold`}>
      {children}
      {hint ? <span className="ml-3 text-small font-normal text-muted">{hint}</span> : null}
    </h3>
  );
}

export function FieldError({ message, id }: { message?: string; id?: string }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="text-small font-medium text-signal-over">
      {message}
    </p>
  );
}

/* ---------- Inputs ---------- */

interface MoneyFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  suffix?: string;
  error?: string;
  ref?: Ref<HTMLInputElement>;
}

/** Number input with a "DT" (or other) unit inside the field, as in Figma. */
export function MoneyField({ label, suffix = "DT", error, id, ref, className = "", ...rest }: MoneyFieldProps) {
  const errorId = `${id}-error`;

  return (
    <div className="flex flex-col gap-(--auth-gap-xs)">
      <label htmlFor={id} className={LABEL_CLASS}>
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          ref={ref}
          type="number"
          inputMode="decimal"
          min="0"
          step="0.001"
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className={`${FIELD_CLASS} pr-24 ${error ? "border-signal-over" : "border-field-border"} ${className}`}
          {...rest}
        />
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 right-(--auth-field-px) flex items-center text-auth-body text-muted"
        >
          {suffix}
        </span>
      </div>
      <FieldError id={errorId} message={error} />
    </div>
  );
}

interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  error?: string;
  ref?: Ref<HTMLSelectElement>;
  children: ReactNode;
}

export function SelectField({ label, error, id, ref, children, className = "", ...rest }: SelectFieldProps) {
  const errorId = `${id}-error`;

  return (
    <div className="flex flex-col gap-(--auth-gap-xs)">
      <label htmlFor={id} className={LABEL_CLASS}>
        {label}
      </label>
      <div className="relative">
        <select
          id={id}
          ref={ref}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className={`${FIELD_CLASS} appearance-none pr-12 ${error ? "border-signal-over" : "border-field-border"} ${className}`}
          {...rest}
        >
          {children}
        </select>
        <ChevronDownIcon className="pointer-events-none absolute top-1/2 right-(--auth-field-px) size-5 -translate-y-1/2 text-ink" />
      </div>
      <FieldError id={errorId} message={error} />
    </div>
  );
}

interface ChipProps {
  selected: boolean;
  onClick: () => void;
  children: ReactNode;
  /** "solid": filled when selected (profile status). "check": tinted with a check. */
  variant?: "solid" | "check";
}

export function Chip({ selected, onClick, children, variant = "check" }: ChipProps) {
  const selectedClass =
    variant === "solid"
      ? "border-primary-hover bg-primary-hover text-on-primary"
      : "border-primary-hover bg-selected text-primary-hover";

  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`inline-flex h-10 items-center gap-2 rounded-pill border px-4 text-small font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
        selected ? selectedClass : "border-line bg-surface text-ink hover:border-primary"
      }`}
    >
      {selected && variant === "check" ? <CheckIcon className="size-4" /> : null}
      {children}
    </button>
  );
}

/* ---------- Editable lists (expenses, instalments, products) ---------- */

/** The bordered box that holds editable rows and the "+ Add …" button. */
export function RowList({ children, addLabel, onAdd }: { children: ReactNode; addLabel: string; onAdd: () => void }) {
  return (
    <div className="overflow-hidden rounded-md border border-line bg-surface">
      {/* empty:hidden: with no rows, only the "+ Add" button shows. */}
      <ul className="divide-y divide-line border-b border-line empty:hidden">{children}</ul>
      <button
        type="button"
        onClick={onAdd}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-small font-semibold text-ink transition-colors hover:bg-selected"
      >
        <PlusIcon className="size-5" />
        {addLabel}
      </button>
    </div>
  );
}

/** Compact input used inside rows. */
export const ROW_INPUT_CLASS =
  "h-10 min-w-0 rounded-sm border border-line bg-surface px-3 text-small text-ink placeholder:text-muted hover:border-primary focus-visible:border-focus focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus aria-invalid:border-signal-over";

/** Name field of a row: takes the space the amounts leave. */
export const ROW_NAME_CLASS = `${ROW_INPUT_CLASS} flex-1 basis-0 font-semibold`;

export function RemoveRowButton({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="flex size-10 shrink-0 items-center justify-center rounded-sm text-muted transition-colors hover:bg-selected hover:text-ink"
    >
      <XIcon className="size-5" />
    </button>
  );
}

/** First error message found in a row's field errors. */
export function firstRowError(rowErrors: unknown): string | undefined {
  if (!rowErrors || typeof rowErrors !== "object") return undefined;
  for (const value of Object.values(rowErrors as Record<string, unknown>)) {
    const message = (value as { message?: unknown } | undefined)?.message;
    if (typeof message === "string") return message;
  }
  return undefined;
}

/* ---------- Side panels ---------- */

export function Panel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-lg border border-line bg-surface p-5 shadow-card ${className}`}>{children}</div>;
}
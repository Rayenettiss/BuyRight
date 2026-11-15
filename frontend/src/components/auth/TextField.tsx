import type { InputHTMLAttributes, Ref } from "react";

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
  ref?: Ref<HTMLInputElement>;
}

export const FIELD_CLASS =
  "h-(--auth-field-h) w-full min-w-0 rounded-(--auth-field-radius) border bg-field px-(--auth-field-px) text-auth-body text-ink placeholder:text-muted focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus";
export const LABEL_CLASS = "text-auth-label text-ink";

export function TextField({ label, error, id, className = "", ref, ...rest }: TextFieldProps) {
  const errorId = `${id}-error`;

  return (
    <div className="flex flex-col gap-(--auth-gap-xs)">
      <label htmlFor={id} className={LABEL_CLASS}>
        {label}
      </label>
      <input
        id={id}
        ref={ref}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        className={`${FIELD_CLASS} ${error ? "border-ink" : "border-field-border"} ${className}`}
        {...rest}
      />
      {error ? (
        <p id={errorId} role="alert" className="text-auth-body font-medium text-ink">
          {error}
        </p>
      ) : null}
    </div>
  );
}

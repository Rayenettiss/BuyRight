import type { InputHTMLAttributes, Ref } from "react";

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
  ref?: Ref<HTMLInputElement>;
}

export const FIELD_CLASS =
  "h-(--height-field) w-full min-w-0 rounded-[10px] border bg-field px-[15px] text-body text-ink placeholder:text-muted focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus";
export const LABEL_CLASS = "text-auth-label text-ink";

export function TextField({ label, error, id, className = "", ref, ...rest }: TextFieldProps) {
  const errorId = `${id}-error`;

  return (
    <div className="flex flex-col gap-[5px]">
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
        <p id={errorId} role="alert" className="text-small font-medium text-ink">
          {error}
        </p>
      ) : null}
    </div>
  );
}

"use client";

import { useState, type InputHTMLAttributes, type Ref } from "react";
import { EyeIcon, EyeOffIcon } from "@/components/ui/icons";
import { FIELD_CLASS, LABEL_CLASS } from "./TextField";

interface PasswordFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: string;
  error?: string;
  /** Smaller eye icon, for two fields side by side (Figma register screen). */
  compact?: boolean;
  ref?: Ref<HTMLInputElement>;
}

export function PasswordField({
  label,
  error,
  id,
  compact = false,
  ref,
  ...rest
}: PasswordFieldProps) {
  const [visible, setVisible] = useState(false);
  const errorId = `${id}-error`;
  const Icon = visible ? EyeIcon : EyeOffIcon;

  return (
    <div className="flex min-w-0 flex-col gap-(--auth-gap-xs)">
      <label htmlFor={id} className={LABEL_CLASS}>
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          ref={ref}
          type={visible ? "text" : "password"}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className={`${FIELD_CLASS} pr-(--auth-eye-w) ${error ? "border-ink" : "border-field-border"}`}
          {...rest}
        />
        <button
          type="button"
          onClick={() => setVisible((current) => !current)}
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
          className="absolute inset-y-0 right-0 flex w-(--auth-eye-w) min-w-10 items-center justify-center rounded-sm text-eye focus-visible:outline-2 focus-visible:outline-focus"
        >
          <Icon className={compact ? "size-(--auth-eye-icon-sm)" : "size-(--auth-eye-icon)"} />
        </button>
      </div>
      {error ? (
        <p id={errorId} role="alert" className="text-auth-body font-medium text-ink">
          {error}
        </p>
      ) : null}
    </div>
  );
}

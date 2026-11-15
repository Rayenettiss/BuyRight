import type { InputHTMLAttributes, Ref } from "react";

interface RememberMeCheckboxProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  ref?: Ref<HTMLInputElement>;
}

export function RememberMeCheckbox({ ref, ...rest }: RememberMeCheckboxProps) {
  return (
    <label className="flex items-center gap-2 text-small text-ink-secondary">
      <input
        type="checkbox"
        ref={ref}
        className="size-4 rounded-sm border border-line accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
        {...rest}
      />
      Remember me
    </label>
  );
}

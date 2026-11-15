import type { InputHTMLAttributes, Ref } from "react";
import { CheckIcon } from "@/components/ui/icons";

interface RememberMeCheckboxProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  ref?: Ref<HTMLInputElement>;
}

export function RememberMeCheckbox({ ref, ...rest }: RememberMeCheckboxProps) {
  return (
    <label className="flex min-h-(--auth-check-row) cursor-pointer items-center gap-(--auth-check-gap) text-auth-body text-primary-hover">
      <span className="relative inline-flex size-(--auth-check) shrink-0">
        <input
          type="checkbox"
          ref={ref}
          className="peer size-full cursor-pointer appearance-none rounded-[max(0.1875rem,0.25em)] border-[1.5px] border-ink bg-transparent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          {...rest}
        />
        <CheckIcon className="pointer-events-none absolute inset-0 m-auto hidden size-[70%] text-ink peer-checked:block" />
      </span>
      Remember me
    </label>
  );
}

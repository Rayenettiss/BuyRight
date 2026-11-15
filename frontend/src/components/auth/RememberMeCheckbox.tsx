import type { InputHTMLAttributes, Ref } from "react";
import { CheckIcon } from "@/components/ui/icons";

interface RememberMeCheckboxProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  ref?: Ref<HTMLInputElement>;
}

export function RememberMeCheckbox({ ref, ...rest }: RememberMeCheckboxProps) {
  return (
    <label className="flex min-h-11 cursor-pointer items-center gap-[10px] text-body text-primary-hover">
      <span className="relative inline-flex size-6 shrink-0">
        <input
          type="checkbox"
          ref={ref}
          className="peer size-6 cursor-pointer appearance-none rounded-sm border-[1.5px] border-ink bg-transparent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          {...rest}
        />
        <CheckIcon className="pointer-events-none absolute inset-1 hidden size-4 text-ink peer-checked:block" />
      </span>
      Remember me
    </label>
  );
}

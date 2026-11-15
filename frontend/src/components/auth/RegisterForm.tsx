"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/Button";
import { isApiError, networkError } from "@/lib/api/errors";
import { registerSchema, type RegisterValues } from "@/lib/auth/schemas";
import { useAuth } from "@/lib/auth/useAuth";
import { FormAlert } from "./FormAlert";
import { PasswordField } from "./PasswordField";
import { RememberMeCheckbox } from "./RememberMeCheckbox";
import { SocialLogin } from "./SocialLogin";
import { TextField } from "./TextField";

const GENERIC_ERROR = "Something went wrong. Please try again.";

export function RegisterForm() {
  const router = useRouter();
  const { register: signUp } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { email: "", password: "", confirmPassword: "", remember: false },
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await signUp(values.email, values.password, values.remember);
      router.replace("/");
    } catch (caught) {
      const error = isApiError(caught) ? caught : networkError();
      if (error.code === "EMAIL_ALREADY_REGISTERED") {
        setError("email", { message: "An account with this email already exists." });
      } else if (
        error.code === "VALIDATION_ERROR" &&
        (error.field === "email" || error.field === "password")
      ) {
        setError(error.field, { message: error.message });
      } else if (error.code === "NETWORK_ERROR") {
        setFormError(error.message);
      } else {
        setFormError(GENERIC_ERROR);
      }
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="flex w-full flex-col gap-(--auth-gap)">
      {formError ? <FormAlert message={formError} /> : null}
      <div className="flex flex-col gap-(--auth-gap-sm)">
        <TextField
          id="register-email"
          label="Email"
          type="email"
          autoComplete="email"
          placeholder="exemple@gmail.com"
          error={errors.email?.message}
          {...register("email")}
        />
        <div className="grid items-start gap-(--auth-gap-sm) sm:grid-cols-2 sm:gap-(--auth-pair-gap)">
          <PasswordField
            id="register-password"
            label="Password"
            compact
            autoComplete="new-password"
            placeholder="*****************"
            error={errors.password?.message}
            {...register("password")}
          />
          <PasswordField
            id="register-confirm-password"
            label="Confirm password"
            compact
            autoComplete="new-password"
            placeholder="*****************"
            error={errors.confirmPassword?.message}
            {...register("confirmPassword")}
          />
        </div>
        <RememberMeCheckbox {...register("remember")} />
      </div>
      <Button
        type="submit"
        variant="deep"
        loading={isSubmitting}
        loadingLabel="Creating account..."
      >
        Register now
      </Button>
      <SocialLogin />
    </form>
  );
}

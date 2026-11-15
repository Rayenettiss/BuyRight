"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/Button";
import { isApiError, networkError } from "@/lib/api/errors";
import { loginSchema, type LoginValues } from "@/lib/auth/schemas";
import { useAuth } from "@/lib/auth/useAuth";
import { FormAlert } from "./FormAlert";
import { PasswordField } from "./PasswordField";
import { RememberMeCheckbox } from "./RememberMeCheckbox";
import { SocialLogin } from "./SocialLogin";
import { TextField } from "./TextField";

const GENERIC_ERROR = "Something went wrong. Please try again.";

export function LoginForm() {
  const router = useRouter();
  const { login } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "", remember: false },
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await login(values.email, values.password, values.remember);
      router.replace("/");
    } catch (caught) {
      const error = isApiError(caught) ? caught : networkError();
      if (error.code === "INVALID_CREDENTIALS") {
        setFormError("The email or password is incorrect.");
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
          id="login-email"
          label="Email"
          type="email"
          autoComplete="email"
          placeholder="exemple@gmail.com"
          error={errors.email?.message}
          {...register("email")}
        />
        <PasswordField
          id="login-password"
          label="Password"
          autoComplete="current-password"
          placeholder="*****************"
          error={errors.password?.message}
          {...register("password")}
        />
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <RememberMeCheckbox {...register("remember")} />
          <Link
            href="/forgot-password"
            className="text-auth-body text-primary-hover underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            Forget password?
          </Link>
        </div>
      </div>
      <Button
        type="submit"
        variant="deep"
        loading={isSubmitting}
        loadingLabel="Logging in..."
      >
        Login
      </Button>
      <SocialLogin />
    </form>
  );
}

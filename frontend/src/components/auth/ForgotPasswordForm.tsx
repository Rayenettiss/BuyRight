"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/Button";
import { LockIcon } from "@/components/ui/icons";
import { isApiError, networkError } from "@/lib/api/errors";
import { requestPasswordReset } from "@/lib/api/password-reset";
import { forgotPasswordSchema, type ForgotPasswordValues } from "@/lib/auth/schemas";
import { FormAlert } from "./FormAlert";
import { ResetCard, ReturnLink } from "./ResetCard";
import { TextField } from "./TextField";

export function ForgotPasswordForm() {
  const [formError, setFormError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ForgotPasswordValues>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email: "" },
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await requestPasswordReset(values.email);
      setSent(true);
    } catch (caught) {
      const error = isApiError(caught) ? caught : networkError();
      if (error.code === "RATE_LIMITED") {
        setFormError("Too many attempts. Please wait a moment and try again.");
      } else if (error.code === "NETWORK_ERROR") {
        setFormError(error.message);
      } else {
        setFormError("Something went wrong. Please try again.");
      }
    }
  });

  if (sent) {
    return (
      <ResetCard
        icon={<LockIcon className="size-10" />}
        title="Check your email"
        description="If an account exists for this email, a reset link has been sent."
      />
    );
  }

  return (
    <ResetCard
      icon={<LockIcon className="size-10" />}
      title="Forgot your password?"
      description="Enter your email to reset it"
      hideReturnLink
    >
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-(--gap-auth)">
        {formError ? <FormAlert message={formError} /> : null}
        <TextField
          id="forgot-email"
          label="Email"
          type="email"
          autoComplete="email"
          placeholder="exemple@gmail.com"
          error={errors.email?.message}
          {...register("email")}
        />
        <Button type="submit" variant="deep" loading={isSubmitting} loadingLabel="Sending...">
          Confirm
        </Button>
      </form>
      <ReturnLink />
    </ResetCard>
  );
}

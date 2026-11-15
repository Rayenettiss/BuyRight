"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button, deepButtonClassName } from "@/components/ui/Button";
import { CheckCircleIcon, KeyIcon, LockIcon } from "@/components/ui/icons";
import { isApiError, networkError } from "@/lib/api/errors";
import { resetPassword } from "@/lib/api/password-reset";
import { resetPasswordSchema, type ResetPasswordValues } from "@/lib/auth/schemas";
import { FormAlert } from "./FormAlert";
import { PasswordField } from "./PasswordField";
import { ResetCard, ReturnLink } from "./ResetCard";

type View = "form" | "success" | "expired";

export function ResetPasswordForm() {
  const token = useSearchParams().get("token");
  const [view, setView] = useState<View>("form");
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { password: "", confirmPassword: "" },
  });

  const onSubmit = handleSubmit(async (values) => {
    if (!token) return;
    setFormError(null);
    try {
      await resetPassword(token, values.password);
      setView("success");
    } catch (caught) {
      const error = isApiError(caught) ? caught : networkError();
      if (error.code === "INVALID_RESET_TOKEN") {
        setView("expired");
      } else if (error.code === "PASSWORD_REUSED") {
        setError("password", {
          message: "Choose a password you have not used before.",
        });
      } else if (error.code === "VALIDATION_ERROR" && error.field === "password") {
        setError("password", { message: error.message });
      } else if (error.code === "RATE_LIMITED") {
        setFormError("Too many attempts. Please wait a moment and try again.");
      } else if (error.code === "NETWORK_ERROR") {
        setFormError(error.message);
      } else {
        setFormError("Something went wrong. Please try again.");
      }
    }
  });

  if (!token || view === "expired") {
    return (
      <ResetCard
        icon={<LockIcon className="size-10" />}
        title="Link not valid"
        description="This reset link is invalid or has expired."
        hideReturnLink
      >
        <Link href="/forgot-password" className={deepButtonClassName}>
          Request a new link
        </Link>
        <ReturnLink />
      </ResetCard>
    );
  }

  if (view === "success") {
    return (
      <ResetCard
        icon={<CheckCircleIcon className="size-10" />}
        title="Password reset!"
        description="Your password has been successfully reset. Click below to continue your access."
        hideReturnLink
      >
        <Link href="/login" className={deepButtonClassName}>
          Confirm
        </Link>
        <ReturnLink />
      </ResetCard>
    );
  }

  return (
    <ResetCard
      icon={<KeyIcon className="size-10" />}
      title="Set your new password"
      description="Your new password should be different from passwords previously used."
      hideReturnLink
    >
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-(--gap-auth)">
        {formError ? <FormAlert message={formError} /> : null}
        <div className="flex flex-col gap-(--gap-auth-sm)">
          <PasswordField
            id="reset-password"
            label="Password"
            autoComplete="new-password"
            placeholder="***************"
            error={errors.password?.message}
            {...register("password")}
          />
          <PasswordField
            id="reset-confirm-password"
            label="Confirm your new password"
            autoComplete="new-password"
            placeholder="***************"
            error={errors.confirmPassword?.message}
            {...register("confirmPassword")}
          />
        </div>
        <Button type="submit" variant="deep" loading={isSubmitting} loadingLabel="Saving...">
          Confirm
        </Button>
      </form>
      <ReturnLink />
    </ResetCard>
  );
}

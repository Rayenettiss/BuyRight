"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useForm, useWatch } from "react-hook-form";

import { FormAlert } from "@/components/auth/FormAlert";
import { PasswordField } from "@/components/auth/PasswordField";
import { TextField } from "@/components/auth/TextField";
import { ME_KEY, deleteAccount, getMe } from "@/lib/api/account";
import { isApiError, networkError, type ApiError } from "@/lib/api/errors";
import {
  deleteAccountConfirmationSchema,
  deleteAccountPasswordSchema,
  type DeleteAccountValues,
} from "@/lib/auth/schemas";
import { useAuth } from "@/lib/auth/useAuth";

const DANGER_BUTTON =
  "inline-flex h-12 items-center justify-center rounded-md border border-signal-over px-6 text-body font-semibold text-signal-over transition-colors hover:bg-page focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60";

/** Settings > Account: delete the account after typing the password (or DELETE for Google-only accounts). */
export function DeleteAccountSection() {
  const router = useRouter();
  const { endSession } = useAuth();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [formError, setFormError] = useState<string | null>(null);

  const meQuery = useQuery({ queryKey: ME_KEY, queryFn: getMe });
  const hasPassword = meQuery.data?.has_password ?? true;

  const {
    register,
    handleSubmit,
    setError,
    reset,
    setFocus,
    control,
    formState: { errors },
  } = useForm<DeleteAccountValues>({
    resolver: zodResolver(hasPassword ? deleteAccountPasswordSchema : deleteAccountConfirmationSchema),
    defaultValues: { secret: "" },
  });
  const secret = useWatch({ control, name: "secret" });

  const mutation = useMutation({
    mutationFn: (values: DeleteAccountValues) =>
      deleteAccount(hasPassword ? { password: values.secret } : { confirmation: values.secret }),
    onSuccess: () => {
      dialogRef.current?.close();
      endSession();
      router.replace("/login?deleted=1");
    },
    onError: (caught) => {
      const error: ApiError = isApiError(caught) ? caught : networkError();
      if (error.field === "password" || error.field === "confirmation") {
        setError("secret", { message: error.message });
      } else {
        setFormError(error.message);
      }
    },
  });

  function open() {
    reset({ secret: "" });
    setFormError(null);
    mutation.reset();
    dialogRef.current?.showModal();
    setFocus("secret");
  }

  function close() {
    if (!mutation.isPending) dialogRef.current?.close();
  }

  // Esc must not close the dialog while the deletion is running.
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const onCancel = (event: Event) => {
      if (mutation.isPending) event.preventDefault();
    };
    dialog.addEventListener("cancel", onCancel);
    return () => dialog.removeEventListener("cancel", onCancel);
  }, [mutation.isPending]);

  const onSubmit = handleSubmit((values) => {
    setFormError(null);
    mutation.mutate(values);
  });

  const fieldError = errors.secret?.message;

  return (
    <div className="flex flex-col gap-4">
      <h2 className="font-display text-heading-3 text-ink">Delete your account</h2>
      <p className="max-w-xl text-body text-muted">
        This deletes your profile, budget, wallet history, wishlist, searches and scans. It cannot be undone.
      </p>
      <div>
        <button type="button" onClick={open} disabled={meQuery.isLoading} className={DANGER_BUTTON}>
          Delete my account
        </button>
      </div>
      {meQuery.isError ? (
        <p role="alert" className="text-small text-signal-over">
          We couldn&rsquo;t check your account. Reload the page and try again.
        </p>
      ) : null}

      <dialog
        ref={dialogRef}
        aria-labelledby={titleId}
        className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-lg border border-line bg-surface p-6 text-ink shadow-card backdrop:bg-black/40"
      >
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
          <h3 id={titleId} className="font-display text-heading-3 text-ink">
            Delete your account?
          </h3>
          <p className="text-small text-muted">
            {hasPassword
              ? "Enter your password to confirm. Everything you saved will be erased."
              : "Your account uses Google sign-in, so there is no password. Type DELETE to confirm."}
          </p>
          {formError ? <FormAlert message={formError} /> : null}
          {hasPassword ? (
            <PasswordField
              id="delete-account-secret"
              label="Password"
              autoComplete="current-password"
              error={fieldError}
              {...register("secret")}
            />
          ) : (
            <TextField
              id="delete-account-secret"
              label="Type DELETE to confirm"
              autoComplete="off"
              error={fieldError}
              {...register("secret")}
            />
          )}
          <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={close}
              disabled={mutation.isPending}
              className="inline-flex h-12 items-center justify-center rounded-md border border-line px-6 text-body font-semibold text-primary hover:bg-selected disabled:opacity-60"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!secret || mutation.isPending}
              className="inline-flex h-12 items-center justify-center rounded-md bg-signal-over px-6 text-body font-semibold text-signal-over-on transition-colors hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {mutation.isPending ? "Deleting…" : "Delete permanently"}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}

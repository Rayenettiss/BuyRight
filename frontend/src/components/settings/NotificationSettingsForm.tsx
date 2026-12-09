"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Controller, useForm } from "react-hook-form";

import { FormAlert } from "@/components/auth/FormAlert";
import { EditFooter, StepLoadState } from "@/components/onboarding/ui";
import { isApiError, networkError } from "@/lib/api/errors";
import {
  getNotificationSettings,
  notificationKeys,
  updateNotificationSettings,
} from "@/lib/api/notifications";
import type { NotificationSettings } from "@/types/notifications";

const OPTIONS: { name: keyof NotificationSettings; label: string; help: string }[] = [
  {
    name: "price_drop",
    label: "Price drops on my wishlist",
    help: "When a saved product costs at least 1 DT (and 1%) less than before.",
  },
  {
    name: "back_in_stock",
    label: "Back in stock on my wishlist",
    help: "When a saved product is on sale again after it was unavailable.",
  },
  {
    name: "payday",
    label: "Salary added to my wallet",
    help: "On your salary day, once the money reaches your wallet.",
  },
];

/** Settings > Notifications: the three switches of the notification bell (M7-03). */
export function NotificationSettingsForm({ onSaved }: { onSaved: () => void }) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const query = useQuery({ queryKey: notificationKeys.settings, queryFn: getNotificationSettings });

  if (query.isError) return <StepLoadState failed onRetry={() => query.refetch()} />;
  if (!query.data) return <StepLoadState failed={false} onRetry={() => {}} />;

  return (
    <SettingsForm
      key={JSON.stringify(query.data)}
      saved={query.data}
      formError={formError}
      onSubmit={async (values) => {
        setFormError(null);
        try {
          const next = await updateNotificationSettings(values);
          queryClient.setQueryData(notificationKeys.settings, next);
          onSaved();
        } catch (caught) {
          setFormError((isApiError(caught) ? caught : networkError()).message);
        }
      }}
    />
  );
}

function SettingsForm({
  saved,
  formError,
  onSubmit,
}: {
  saved: NotificationSettings;
  formError: string | null;
  onSubmit: (values: NotificationSettings) => Promise<void>;
}) {
  const { control, handleSubmit, reset, formState } = useForm<NotificationSettings>({
    defaultValues: saved,
  });
  const mutation = useMutation({ mutationFn: onSubmit });

  return (
    <form onSubmit={handleSubmit((values) => mutation.mutateAsync(values))} noValidate>
      <h2 className="text-h3 font-semibold text-ink">In-app notifications</h2>
      <p className="mt-1 text-small text-ink-secondary">
        They appear under the bell in the header. Switch off the ones you do not want.
      </p>

      <ul className="mt-5 flex flex-col divide-y divide-line">
        {OPTIONS.map((option) => (
          <li key={option.name} className="flex items-center justify-between gap-6 py-4">
            <span className="min-w-0">
              <span id={`notify-${option.name}-label`} className="block text-body font-semibold text-ink">
                {option.label}
              </span>
              <span id={`notify-${option.name}-help`} className="mt-0.5 block text-small text-ink-secondary">
                {option.help}
              </span>
            </span>
            <Controller
              control={control}
              name={option.name}
              render={({ field }) => (
                <button
                  type="button"
                  role="switch"
                  aria-checked={field.value}
                  aria-labelledby={`notify-${option.name}-label`}
                  aria-describedby={`notify-${option.name}-help`}
                  onClick={() => field.onChange(!field.value)}
                  onBlur={field.onBlur}
                  className="flex h-10 w-14 shrink-0 items-center justify-center rounded-pill focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
                >
                  <span
                    aria-hidden="true"
                    className={`relative h-7 w-12 rounded-pill transition-colors ${field.value ? "bg-primary" : "bg-line"}`}
                  >
                    <span
                      className={`absolute left-0.5 top-0.5 size-6 rounded-pill bg-surface shadow-card transition-transform ${
                        field.value ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </span>
                </button>
              )}
            />
          </li>
        ))}
      </ul>

      {formError ? (
        <div className="mt-4">
          <FormAlert message={formError} />
        </div>
      ) : null}

      <EditFooter
        submitting={mutation.isPending || formState.isSubmitting}
        dirty={formState.isDirty}
        onDiscard={() => reset(saved)}
      />
    </form>
  );
}

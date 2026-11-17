"use client";

import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { TextField } from "@/components/auth/TextField";
import { LockIcon, UserIcon } from "@/components/ui/icons";
import { getProfile, saveProfile } from "@/lib/api/onboarding";
import { PROFILE_KEY } from "@/lib/onboarding/keys";
import {
  STATUSES,
  profileSchema,
  type ProfileInput,
  type ProfileValues,
} from "@/lib/onboarding/schemas";
import type { StepProps } from "@/lib/onboarding/types";
import {
  Chip,
  FieldError,
  SectionLabel,
  StepFooter,
  StepLoadState,
  StepShell,
} from "../ui";


/** The backend stores one full_name; the design asks for first + last name. */
function splitName(fullName: string | null | undefined) {
  const parts = (fullName ?? "").trim().split(/\s+/).filter(Boolean);
  return { first_name: parts[0] ?? "", last_name: parts.slice(1).join(" ") };
}

export function ProfileStep({ onComplete, onBack, onSkip }: StepProps) {
  const queryClient = useQueryClient();
  const [submitError, setSubmitError] = useState("");

  const profileQuery = useQuery({ queryKey: PROFILE_KEY, queryFn: getProfile });

  const {
    control,
    register,
    handleSubmit,
    setValue,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<ProfileInput, unknown, ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: { first_name: "", last_name: "", city: "", phone: "", status: "student" },
  });

  // Pre-fill with what the user saved before.
  useEffect(() => {
    const saved = profileQuery.data;
    if (!saved) return;
    reset({
      ...splitName(saved.full_name),
      city: saved.city ?? "",
      phone: saved.phone ?? "",
      status: saved.status ?? "student",
    });
  }, [profileQuery.data, reset]);

  const status = useWatch({ control, name: "status" });

  async function onSubmit(values: ProfileValues) {
    setSubmitError("");
    try {
      await saveProfile({
        full_name: `${values.first_name} ${values.last_name}`,
        city: values.city,
        phone: values.phone || null,
        status: values.status,
      });
      await queryClient.invalidateQueries({ queryKey: PROFILE_KEY });
      onComplete();
    } catch {
      setSubmitError("Unable to save your profile. Please try again.");
    }
  }

  if (profileQuery.isPending || profileQuery.isError) {
    return <StepLoadState failed={profileQuery.isError} onRetry={() => void profileQuery.refetch()} />;
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate>
      <StepShell
        title="Complete your profile"
        subtitle="Tell us a little about you so we can personalise your results."
        error={submitError}
        aside={
          <>
            <div className="flex flex-col items-center gap-3 rounded-lg border border-primary-hover bg-surface p-8 text-center">
              <span className="flex size-24 items-center justify-center rounded-pill border-2 border-dashed border-muted bg-selected text-muted">
                <UserIcon className="size-12" />
              </span>
              <p className="text-heading-3 text-ink">Profile photo</p>
              <p className="text-small text-ink-secondary">Optional, JPG or PNG, up to 2 MB</p>
              <button
                type="button"
                disabled
                aria-describedby="photo-soon"
                className="mt-2 h-11 cursor-not-allowed rounded-md border border-primary-hover px-6 text-small font-semibold text-primary-hover opacity-60"
              >
                Upload photo
              </button>
              <p id="photo-soon" className="text-small text-muted">
                Photo upload is coming soon.
              </p>
            </div>

            <div className="flex items-center gap-5 rounded-lg bg-selected px-6 py-4">
              <LockIcon className="size-7 shrink-0 text-primary-hover" />
              <p className="text-small text-ink-secondary">
                Your details stay private. We only use them to personalise your results.
              </p>
            </div>
          </>
        }
        footer={<StepFooter onBack={onBack} onSkip={onSkip} submitting={isSubmitting} />}
      >
        <div className="grid gap-5 sm:grid-cols-2">
          <TextField
            id="first_name"
            label="First name"
            placeholder="First name"
            autoComplete="given-name"
            {...register("first_name")}
            error={errors.first_name?.message}
          />
          <TextField
            id="last_name"
            label="Last name"
            placeholder="Last name"
            autoComplete="family-name"
            {...register("last_name")}
            error={errors.last_name?.message}
          />
          <TextField
            id="city"
            label="City or governorate"
            placeholder="Tunis"
            autoComplete="address-level2"
            {...register("city")}
            error={errors.city?.message}
          />
          <TextField
            id="phone"
            label="Phone number (optional)"
            placeholder="+216"
            type="tel"
            autoComplete="tel"
            {...register("phone")}
            error={errors.phone?.message}
          />
        </div>

        <div className="flex flex-col gap-3">
          <SectionLabel>Current status</SectionLabel>
          <div className="flex flex-wrap gap-3" role="group" aria-label="Current status">
            {STATUSES.map((option) => (
              <Chip
                key={option.value}
                variant="solid"
                selected={status === option.value}
                onClick={() => setValue("status", option.value, { shouldValidate: true })}
              >
                {option.label}
              </Chip>
            ))}
          </div>
          <FieldError message={errors.status?.message} />
        </div>
      </StepShell>
    </form>
  );
}
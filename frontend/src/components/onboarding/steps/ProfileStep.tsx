
"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";

import { Button } from "@/components/ui/Button";
import { FormAlert } from "@/components/auth/FormAlert";
import { TextField, FIELD_CLASS, LABEL_CLASS } from "@/components/auth/TextField";
import { saveProfile } from "@/lib/api/onboarding";
import {
  profileSchema,
  type ProfileValues,
} from "@/lib/onboarding/schemas";

interface ProfileStepProps {
  onComplete: () => void;
  onSkip: () => void;
}

export function ProfileStep({ onComplete, onSkip }: ProfileStepProps) {
  const [submitError, setSubmitError] = useState("");

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      full_name: "",
      city: "",
      phone: "",
      status: "student",
    },
  });

  async function onSubmit(values: ProfileValues) {
    setSubmitError("");

    try {
      await saveProfile({
        ...values,
        phone: values.phone?.trim() || null,
      });

      onComplete();
    } catch {
      setSubmitError("Unable to save your profile. Please try again.");
    }
  }

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      className="flex flex-col gap-6"
    >
      <div className="flex flex-col gap-2">
        <h2 className="font-display text-heading-2 text-ink">
          Tell us about yourself
        </h2>
        <p className="text-body text-muted">
Let&apos;s start with a few details to personalize your BuyRight experience.        </p>
      </div>

      {submitError ? <FormAlert message={submitError} /> : null}

      <TextField
        id="full_name"
        label="Full name"
        placeholder="Enter your full name"
        autoComplete="name"
        {...register("full_name")}
        error={errors.full_name?.message}
      />

      <TextField
        id="city"
        label="City"
        placeholder="Enter your city"
        autoComplete="address-level2"
        {...register("city")}
        error={errors.city?.message}
      />

      <TextField
        id="phone"
        label="Phone number (optional)"
        placeholder="Enter your phone number"
        type="tel"
        autoComplete="tel"
        {...register("phone")}
        error={errors.phone?.message}
      />

      <div className="flex flex-col gap-(--auth-gap-xs)">
        <label htmlFor="status" className={LABEL_CLASS}>
          Current status
        </label>
        <select
          id="status"
          className={`${FIELD_CLASS} border-field-border`}
          {...register("status")}
        >
          <option value="student">Student</option>
          <option value="employee">Employee</option>
          <option value="freelance">Freelancer</option>
          <option value="other">Other</option>
        </select>
      </div>

      <div className="flex flex-col gap-3">
        <Button type="submit" loading={isSubmitting}>
          Continue
        </Button>

        <button
          type="button"
          onClick={onSkip}
          disabled={isSubmitting}
          className="text-body text-muted transition-colors hover:text-ink disabled:opacity-60"
        >
          Skip for now
        </button>
      </div>
    </form>
  );
}

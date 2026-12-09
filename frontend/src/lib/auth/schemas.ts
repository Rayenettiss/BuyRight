import { z } from "zod";

const emailField = z
  .string()
  .trim()
  .min(1, "Enter your email address.")
  .pipe(z.email("Enter a valid email address."));

// Mirrors the backend RegisterRequest: 8 to 128 characters.
const newPasswordField = z
  .string()
  .min(8, "Use at least 8 characters.")
  .max(128, "Use at most 128 characters.");

export const loginSchema = z.object({
  email: emailField,
  password: z
    .string()
    .min(1, "Enter your password.")
    .max(128, "Use at most 128 characters."),
  remember: z.boolean(),
});

export const registerSchema = z
  .object({
    email: emailField,
    password: newPasswordField,
    confirmPassword: z.string().min(1, "Confirm your password."),
    remember: z.boolean(),
  })
  .refine((values) => values.password === values.confirmPassword, {
    message: "The passwords do not match.",
    path: ["confirmPassword"],
  });

export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterValues = z.infer<typeof registerSchema>;

export const forgotPasswordSchema = z.object({ email: emailField });

export const resetPasswordSchema = z
  .object({
    password: newPasswordField,
    confirmPassword: z.string().min(1, "Confirm your new password."),
  })
  .refine((values) => values.password === values.confirmPassword, {
    message: "The passwords do not match.",
    path: ["confirmPassword"],
  });

export type ForgotPasswordValues = z.infer<typeof forgotPasswordSchema>;
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>;

/** Delete account: password accounts re-enter it, Google-only accounts type DELETE. */
export const deleteAccountPasswordSchema = z.object({
  secret: z.string().min(1, "Enter your password.").max(128, "Use 128 characters or fewer."),
});
export const deleteAccountConfirmationSchema = z.object({
  secret: z
    .string()
    .trim()
    .min(1, "Type DELETE to confirm.")
    .refine((value) => value === "DELETE", "Type DELETE in capital letters."),
});
export type DeleteAccountValues = z.infer<typeof deleteAccountPasswordSchema>;

import type { Metadata } from "next";
import { AuthCard } from "@/components/auth/AuthCard";
import { RegisterForm } from "@/components/auth/RegisterForm";

export const metadata: Metadata = { title: "Sign up | BuyRight" };

export default function RegisterPage() {
  return (
    <AuthCard
      active="register"
      title="Get started now"
      subtitle="Please enter your details to create an account."
    >
      <RegisterForm />
    </AuthCard>
  );
}

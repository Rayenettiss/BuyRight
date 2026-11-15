import type { Metadata } from "next";
import { AuthCard } from "@/components/auth/AuthCard";
import { LoginForm } from "@/components/auth/LoginForm";

export const metadata: Metadata = { title: "Login | BuyRight" };

export default function LoginPage() {
  return (
    <AuthCard
      active="login"
      title="Welcome back"
      subtitle="Enter your email and password to access your account."
    >
      <LoginForm />
    </AuthCard>
  );
}

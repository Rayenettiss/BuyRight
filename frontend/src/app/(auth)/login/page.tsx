import type { Metadata } from "next";
import { Suspense } from "react";
import { GoogleErrorAlert } from "@/components/auth/GoogleErrorAlert";
import { LoginForm } from "@/components/auth/LoginForm";

export const metadata: Metadata = { title: "Login | BuyRight" };

export default function LoginPage() {
  return (
    <>
      <Suspense fallback={null}>
        <GoogleErrorAlert />
      </Suspense>
      <LoginForm />
    </>
  );
}

import type { Metadata } from "next";
import { GoogleCallback } from "@/components/auth/GoogleCallback";

export const metadata: Metadata = { title: "Signing in | BuyRight" };

export default function GoogleCallbackPage() {
  return <GoogleCallback />;
}

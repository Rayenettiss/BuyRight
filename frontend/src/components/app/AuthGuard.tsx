"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useAuth } from "@/lib/auth/useAuth";
import { SessionSkeleton } from "./SessionSkeleton";

interface AuthGuardProps {
  children: ReactNode;
}

/** Keeps signed-out users out of the (app) pages. */
export function AuthGuard({ children }: AuthGuardProps) {
  const router = useRouter();
  const { status } = useAuth();

  useEffect(() => {
    if (status === "unauthenticated") router.replace("/login");
  }, [status, router]);

  if (status !== "authenticated") return <SessionSkeleton />;
  return <>{children}</>;
}

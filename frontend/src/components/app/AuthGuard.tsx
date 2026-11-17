"use client";

import { useEffect, type ReactNode } from "react";
import { useAuth } from "@/lib/auth/useAuth";
import { redirectTo } from "@/lib/navigation";
import { SessionSkeleton } from "./SessionSkeleton";

interface AuthGuardProps {
  children: ReactNode;
}

/** Keeps signed-out users out of the (app) pages. */
export function AuthGuard({ children }: AuthGuardProps) {
  const { status } = useAuth();

  useEffect(() => {
    if (status === "unauthenticated") redirectTo("/login");
  }, [status]);

  if (status !== "authenticated") return <SessionSkeleton />;
  return <>{children}</>;
}

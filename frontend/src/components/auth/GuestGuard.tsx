"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { SessionSkeleton } from "@/components/app/SessionSkeleton";
import { useAuth } from "@/lib/auth/useAuth";

interface GuestGuardProps {
  children: ReactNode;
}

/** Sends already signed-in users away from /login and /register. */
export function GuestGuard({ children }: GuestGuardProps) {
  const router = useRouter();
  const { isAuthenticated } = useAuth();

  useEffect(() => {
    if (isAuthenticated) router.replace("/");
  }, [isAuthenticated, router]);

  if (isAuthenticated) return <SessionSkeleton />;
  return <>{children}</>;
}

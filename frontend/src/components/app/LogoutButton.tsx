"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { useAuth } from "@/lib/auth/useAuth";

export function LogoutButton() {
  const { logout } = useAuth();
  const [pending, setPending] = useState(false);

  async function handleLogout() {
    setPending(true);
    await logout();
  }

  return (
    <Button onClick={handleLogout} loading={pending} loadingLabel="Logging out...">
      Logout
    </Button>
  );
}

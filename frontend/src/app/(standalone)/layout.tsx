import type { ReactNode } from "react";
export default function StandaloneLayout({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-page p-(--auth-page-pad)">
      {children}
    </main>
  );
}

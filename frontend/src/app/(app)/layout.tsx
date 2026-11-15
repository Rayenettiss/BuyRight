import { AuthGuard } from "@/components/app/AuthGuard";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return <AuthGuard>{children}</AuthGuard>;
}

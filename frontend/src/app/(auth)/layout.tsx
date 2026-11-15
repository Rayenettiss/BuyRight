import { GuestGuard } from "@/components/auth/GuestGuard";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return <GuestGuard>{children}</GuestGuard>;
}

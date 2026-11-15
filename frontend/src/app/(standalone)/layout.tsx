export default function StandaloneLayout({ children }: LayoutProps<"/">) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-page p-(--auth-page-pad)">
      {children}
    </main>
  );
}

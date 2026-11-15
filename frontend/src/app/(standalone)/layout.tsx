export default function StandaloneLayout({ children }: LayoutProps<"/">) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-page p-4 sm:p-6 lg:p-10">
      {children}
    </main>
  );
}

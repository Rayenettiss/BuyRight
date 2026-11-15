export default function StandaloneLayout({ children }: LayoutProps<"/">) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-page px-4 py-10">
      {children}
    </main>
  );
}

import { LogoutButton } from "@/components/app/LogoutButton";

export default function HomePage() {
  return (
    <main className="flex min-h-screen flex-1 items-center justify-center bg-page p-6">
      <section className="flex w-full max-w-md flex-col gap-6 rounded-lg border border-line bg-surface p-8">
        <h1 className="font-display text-heading-2 text-ink">You are signed in</h1>
        <p className="text-body text-muted">
          Welcome to BuyRight. Your search, wishlist and wallet will appear here soon.
        </p>
        <LogoutButton />
      </section>
    </main>
  );
}

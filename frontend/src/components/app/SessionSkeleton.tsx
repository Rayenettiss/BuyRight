export function SessionSkeleton() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex min-h-screen flex-1 items-center justify-center bg-page p-6"
    >
      <span className="sr-only">Loading your session</span>
      <div className="flex w-full max-w-md animate-pulse flex-col gap-4 rounded-lg border border-line bg-surface p-8">
        <div className="h-6 w-1/2 rounded-sm bg-selected" />
        <div className="h-4 w-full rounded-sm bg-selected" />
        <div className="h-4 w-3/4 rounded-sm bg-selected" />
        <div className="mt-4 h-12 w-full rounded-md bg-selected" />
      </div>
    </div>
  );
}

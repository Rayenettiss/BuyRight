interface PagePlaceholderProps {
  title: string;
  description: string;
}

/** Static page inside the app layout, until the feature is built. */
export function PagePlaceholder({ title, description }: PagePlaceholderProps) {
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-8 md:px-12 md:py-12">
      <div className="flex flex-col gap-2">
        <h1 className="font-display text-heading-2 text-ink">{title}</h1>
        <p className="text-body text-muted">{description}</p>
      </div>
      <div className="flex min-h-64 items-center justify-center rounded-lg border border-dashed border-line bg-surface p-8">
        <p className="text-body text-muted">Coming soon.</p>
      </div>
    </div>
  );
}

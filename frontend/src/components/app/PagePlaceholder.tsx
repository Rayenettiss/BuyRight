import { PageContainer, PageHeader } from "./PageContainer";

interface PagePlaceholderProps {
  title: string;
  description: string;
}

/** Static page inside the app layout, until the feature is built. */
export function PagePlaceholder({ title, description }: PagePlaceholderProps) {
  return (
    <PageContainer>
      <PageHeader title={title} description={description} />
      <section className="flex min-h-64 flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-line bg-surface p-8 text-center">
        <p className="font-display text-heading-3 text-ink">Coming soon</p>
        <p className="text-body text-muted">We are still building this page.</p>
      </section>
    </PageContainer>
  );
}

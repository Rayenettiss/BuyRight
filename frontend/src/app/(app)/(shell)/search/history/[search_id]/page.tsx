import Link from "next/link";
import { PageContainer, PRIMARY_LINK } from "@/components/app/PageContainer";
import { SearchHistoryDetailClient } from "@/components/search/SearchHistoryDetailClient";

export default async function SearchHistoryDetailPage({
  params,
}: {
  params: Promise<{ search_id: string }>;
}) {
  const { search_id } = await params;
  const searchId = Number(search_id);

  if (!/^\d+$/.test(search_id) || !Number.isSafeInteger(searchId) || searchId < 1) {
    return (
      <PageContainer>
        <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center shadow-card">
          <h1 className="font-display text-heading-2 text-ink">Search not found</h1>
          <p className="mx-auto mt-3 max-w-lg text-body text-muted">
            The search ID must be a positive whole number.
          </p>
          <Link href="/search/history" className={`${PRIMARY_LINK} mt-6`}>
            Back to history
          </Link>
        </section>
      </PageContainer>
    );
  }

  return <SearchHistoryDetailClient searchId={searchId} />;
}

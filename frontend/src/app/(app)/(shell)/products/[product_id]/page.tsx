import Link from "next/link";
import { PageContainer, PRIMARY_LINK } from "@/components/app/PageContainer";
import { ProductDetailClient } from "@/components/products/ProductDetailClient";

export default async function ProductDetailPage({
  params,
}: {
  params: Promise<{ product_id: string }>;
}) {
  const { product_id } = await params;
  const productId = Number(product_id);

  if (!/^\d+$/.test(product_id) || !Number.isSafeInteger(productId) || productId < 1) {
    return (
      <PageContainer>
        <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center shadow-card">
          <h1 className="font-display text-heading-2 text-ink">Product not found</h1>
          <p className="mx-auto mt-3 max-w-lg text-body text-muted">
            The product ID must be a positive whole number.
          </p>
          <Link href="/results" className={`${PRIMARY_LINK} mt-6`}>
            Back to results
          </Link>
        </section>
      </PageContainer>
    );
  }

  return <ProductDetailClient productId={productId} />;
}

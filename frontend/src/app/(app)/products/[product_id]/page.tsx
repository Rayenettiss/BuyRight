import Link from "next/link";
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
      <main className="flex min-h-screen flex-1 items-center justify-center bg-page px-4 py-10">
        <section className="w-full max-w-lg rounded-lg border border-line bg-surface p-8 text-center shadow-card">
          <h1 className="font-display text-heading-2 text-ink">Produit introuvable</h1>
          <p className="mt-3 text-body text-muted">
            L’identifiant du produit doit être un entier positif.
          </p>
          <Link
            href="/results"
            className="mt-6 inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            Retour aux résultats
          </Link>
        </section>
      </main>
    );
  }

  return <ProductDetailClient productId={productId} />;
}

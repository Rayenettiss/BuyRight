"use client";

import { HeartIcon } from "@/components/ui/icons";
import { useSavedIds, useToggleSaved } from "@/lib/wishlist/useWishlist";

interface WishlistButtonProps {
  productId: number;
  productName: string;
  /** "icon": round heart over a product card. "full": labelled button on the product page. */
  variant?: "icon" | "full";
  className?: string;
}

/** Heart that saves a product to the wishlist, or removes it. */
export function WishlistButton({ productId, productName, variant = "icon", className = "" }: WishlistButtonProps) {
  const savedIds = useSavedIds();
  const toggle = useToggleSaved();
  const saved = savedIds.data?.includes(productId) ?? false;
  const label = saved ? `Remove ${productName} from your wishlist` : `Save ${productName} to your wishlist`;

  function onClick() {
    toggle.mutate({ productId, save: !saved });
  }

  const heart = (
    <HeartIcon
      className={variant === "icon" ? "size-5" : "size-5 shrink-0"}
      fill={saved ? "currentColor" : "none"}
    />
  );

  if (variant === "full") {
    return (
      <button
        type="button"
        onClick={onClick}
        disabled={savedIds.isLoading}
        aria-pressed={saved}
        aria-label={label}
        className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-md border px-5 text-body font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:opacity-60 ${
          saved ? "border-signal-over bg-signal-over-tint text-signal-over" : "border-line bg-surface text-primary hover:bg-selected"
        } ${className}`}
      >
        {heart}
        {saved ? "Saved to wishlist" : "Save to wishlist"}
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={onClick}
      disabled={savedIds.isLoading}
      aria-pressed={saved}
      aria-label={label}
      title={saved ? "Remove from wishlist" : "Save to wishlist"}
      className={`flex size-10 items-center justify-center rounded-pill bg-surface shadow-card transition-colors hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:opacity-60 ${
        saved ? "text-signal-over" : "text-ink-secondary"
      } ${className}`}
    >
      {heart}
    </button>
  );
}

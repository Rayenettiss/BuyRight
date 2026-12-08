"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { checkOffer } from "@/lib/api/products";

interface GoToShopButtonProps {
  offerId: number;
  url: string;
  shopName: string;
}

const BUTTON =
  "relative inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-wait disabled:opacity-70 sm:w-auto";

/**
 * "Go to the shop": asks the API to check the page first. A product the shop
 * removed is never opened (the user would land on a 404); its offer becomes
 * unavailable and the page refreshes. If the check cannot run, the link opens.
 */
export function GoToShopButton({ offerId, url, shopName }: GoToShopButtonProps) {
  const queryClient = useQueryClient();
  const [checking, setChecking] = useState(false);
  const [gone, setGone] = useState(false);

  async function go() {
    // Opened now, during the click: a window opened after the request would be blocked.
    const tab = window.open("about:blank", "_blank");
    if (tab) tab.opener = null;
    setChecking(true);
    try {
      const result = await checkOffer(offerId);
      if (result.status === "gone") {
        tab?.close();
        setGone(true);
        void queryClient.invalidateQueries({ queryKey: ["product-detail"] });
        void queryClient.invalidateQueries({ queryKey: ["products"] });
        void queryClient.invalidateQueries({ queryKey: ["wishlist"] });
        return;
      }
      if (tab) tab.location.href = url;
      else window.location.assign(url);
    } catch {
      // The check is a courtesy: when it fails, the shop link still opens.
      if (tab) tab.location.href = url;
      else window.location.assign(url);
    } finally {
      setChecking(false);
    }
  }

  if (gone) {
    return (
      <p role="status" className="mt-4 rounded-md bg-page p-3 text-small text-ink-secondary">
        This product is no longer on {shopName}. We removed it from your results.
      </p>
    );
  }

  return (
    <button type="button" onClick={() => void go()} disabled={checking} className={`mt-4 ${BUTTON}`}>
      {checking ? "Checking the shop…" : "Go to the shop"}
      <span className="sr-only"> {shopName}</span>
    </button>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addToWishlist,
  getWishlistIds,
  removeFromWishlist,
  wishlistQueryKeys,
} from "@/lib/api/wishlist";

/** The ids of the products the user saved (one shared request for every heart). */
export function useSavedIds() {
  return useQuery({
    queryKey: wishlistQueryKeys.ids,
    queryFn: getWishlistIds,
    staleTime: 60_000,
  });
}

/**
 * Saves or removes a product. The heart changes at once (optimistic) and
 * goes back if the request fails.
 */
export function useToggleSaved() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ productId, save }: { productId: number; save: boolean }) => {
      if (save) await addToWishlist(productId);
      else await removeFromWishlist(productId);
    },
    onMutate: async ({ productId, save }) => {
      await queryClient.cancelQueries({ queryKey: wishlistQueryKeys.ids });
      const previous = queryClient.getQueryData<number[]>(wishlistQueryKeys.ids);
      queryClient.setQueryData<number[]>(wishlistQueryKeys.ids, (ids = []) =>
        save ? [...new Set([...ids, productId])] : ids.filter((id) => id !== productId),
      );
      return { previous };
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) queryClient.setQueryData(wishlistQueryKeys.ids, context.previous);
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: wishlistQueryKeys.all });
      // Saving feeds the preferences (its category), which moves scores.
      void queryClient.invalidateQueries({ queryKey: ["products"] });
    },
  });
}

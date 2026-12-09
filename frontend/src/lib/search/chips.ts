import type { SearchParamsState } from "@/lib/search/params";

export type ChipKind = "category" | "min_price" | "max_price" | "include_brand" | "exclude_brand" | "must_have";

export interface Chip {
  kind: ChipKind;
  label: string;
  value: string;
}

function amount(value: number): string {
  return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(3)));
}

/**
 * The constraints of an understood search (the ones in the URL), as the chips the
 * user sees and edits. Same words as POST /search/understand: "Laptops",
 * "Up to 1500 DT", "From 300 DT", "Brand: Dell", "Not Lenovo", "16GB RAM".
 */
export function chipsOf(state: SearchParamsState, categoryName: string | null): Chip[] {
  const chips: Chip[] = [];
  if (state.categoryId !== undefined && categoryName) chips.push({ kind: "category", label: categoryName, value: String(state.categoryId) });
  if (state.minPrice !== undefined) chips.push({ kind: "min_price", label: `From ${amount(state.minPrice)} DT`, value: amount(state.minPrice) });
  if (state.maxPrice !== undefined) chips.push({ kind: "max_price", label: `Up to ${amount(state.maxPrice)} DT`, value: amount(state.maxPrice) });
  for (const brand of state.includeBrands) chips.push({ kind: "include_brand", label: `Brand: ${brand}`, value: brand });
  for (const brand of state.excludeBrands) chips.push({ kind: "exclude_brand", label: `Not ${brand}`, value: brand });
  for (const term of state.mustHave) chips.push({ kind: "must_have", label: term, value: term });
  return chips;
}

/** The URL state without one chip (a new search is run with it). */
export function withoutChip(state: SearchParamsState, chip: Chip): SearchParamsState {
  switch (chip.kind) {
    case "category":
      return { ...state, categoryId: undefined };
    case "min_price":
      return { ...state, minPrice: undefined };
    case "max_price":
      return { ...state, maxPrice: undefined };
    case "include_brand":
      return { ...state, includeBrands: state.includeBrands.filter((value) => value !== chip.value) };
    case "exclude_brand":
      return { ...state, excludeBrands: state.excludeBrands.filter((value) => value !== chip.value) };
    case "must_have":
      return { ...state, mustHave: state.mustHave.filter((value) => value !== chip.value) };
  }
}

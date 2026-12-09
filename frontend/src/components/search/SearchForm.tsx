"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm, useWatch } from "react-hook-form";

import { AddShopLink } from "@/components/shops/AddShopLink";
import { Button } from "@/components/ui/Button";
import { CameraIcon, CheckIcon, ChevronDownIcon, SearchIcon } from "@/components/ui/icons";
import { getCategories, getFinancialSummary, getMyShops } from "@/lib/api/onboarding";
import { searchQueryKeys, understandSearch } from "@/lib/api/search";
import { SHOPS_KEY, getSupportedShops, type ShopLinkResult } from "@/lib/api/shops";
import { formatDt } from "@/lib/budget/format";
import { SUMMARY_KEY } from "@/lib/onboarding/keys";
import {
  MAX_SIMILARITY,
  MIN_SIMILARITY,
  cleanQuery,
  requestKey,
  searchFormSchema,
  toRequest,
  toSearchParams,
  type SearchFormValues,
  type SearchParamsState,
} from "@/lib/search/params";

const MY_SHOPS_KEY = ["onboarding", "my-shops"] as const;
const CATEGORIES_KEY = ["catalog", "categories"] as const;

const FIELD =
  "h-12 w-full rounded-md border border-line bg-page px-4 text-body text-ink placeholder:text-muted focus:border-focus focus:bg-surface focus:outline-none aria-invalid:border-signal-over";

function toFormValues(initial: SearchParamsState): Partial<SearchFormValues> {
  return {
    // The sentence the user typed, when the URL holds only its product words.
    q: initial.label ?? initial.q,
    label: initial.label,
    ai: initial.ai,
    minPrice: initial.minPrice,
    includeBrands: initial.includeBrands,
    excludeBrands: initial.excludeBrands,
    mustHave: initial.mustHave,
    maxPrice: initial.maxPrice,
    categoryId: initial.categoryId,
    shopIds: initial.shopIds ?? [],
    match: initial.match,
    minSimilarity: initial.minSimilarity,
    mode: initial.mode,
  };
}

function FieldLabel({ htmlFor, children }: { htmlFor?: string; children: string }) {
  return (
    <label htmlFor={htmlFor} className="text-small font-semibold text-ink">
      {children}
    </label>
  );
}

function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="mt-1 text-small font-medium text-signal-over">
      {message}
    </p>
  );
}

/**
 * The search box and its filters: words, an amount in DT, a category, the shops
 * to look in, and whether to search the shops now or the products already found.
 * Submitting puts everything in the URL (?q&max&cat&shops&match&sim&mode), which
 * the results below read: a refresh, the back button and a link all keep the search.
 */
export function SearchForm({ initial }: { initial: SearchParamsState }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const ids = useId();
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [understanding, setUnderstanding] = useState(false);
  const [addedShops, setAddedShops] = useState<{ id: number; name: string }[]>([]);

  const categoriesQuery = useQuery({ queryKey: CATEGORIES_KEY, queryFn: getCategories });
  const shopsQuery = useQuery({ queryKey: SHOPS_KEY, queryFn: getSupportedShops });
  const myShopsQuery = useQuery({ queryKey: MY_SHOPS_KEY, queryFn: getMyShops });
  const summaryQuery = useQuery({ queryKey: SUMMARY_KEY, queryFn: getFinancialSummary, retry: false });

  const {
    register,
    handleSubmit,
    control,
    setValue,
    getValues,
    formState: { errors },
  } = useForm<SearchFormValues>({
    resolver: zodResolver(searchFormSchema),
    defaultValues: toFormValues(initial),
  });

  const q = useWatch({ control, name: "q" }) ?? "";
  const mode = useWatch({ control, name: "mode" });
  const match = useWatch({ control, name: "match" });
  const similarity = useWatch({ control, name: "minSimilarity" });
  const selectedShops = useWatch({ control, name: "shopIds" }) ?? [];

  const shops = useMemo(() => {
    const list = (shopsQuery.data ?? []).filter((shop) => shop.is_active).map((shop) => ({ id: shop.id, name: shop.name }));
    for (const extra of addedShops) if (!list.some((shop) => shop.id === extra.id)) list.push(extra);
    return list;
  }, [shopsQuery.data, addedShops]);

  // The user's own shops are ticked first; with none, every active shop is.
  const defaultsApplied = useRef(initial.shopIds !== null);
  const ready = !shopsQuery.isPending && !myShopsQuery.isPending;
  useEffect(() => {
    if (defaultsApplied.current || !ready) return;
    defaultsApplied.current = true;
    const active = new Set(shops.map((shop) => shop.id));
    const mine = (myShopsQuery.data?.shop_ids ?? []).filter((id) => active.has(id));
    const pick = mine.length > 0 ? mine : shops.map((shop) => shop.id);
    if (getValues("shopIds").length === 0) setValue("shopIds", pick, { shouldValidate: false });
  }, [ready, shops, myShopsQuery.data, getValues, setValue]);

  function toggleShop(id: number) {
    const next = selectedShops.includes(id) ? selectedShops.filter((value) => value !== id) : [...selectedShops, id];
    setValue("shopIds", next, { shouldValidate: true, shouldDirty: true });
  }

  function handleShopAdded(result: ShopLinkResult) {
    setAddedShops((current) => (current.some((shop) => shop.id === result.shop.id) ? current : [...current, { id: result.shop.id, name: result.shop.name }]));
    const current = getValues("shopIds");
    if (!current.includes(result.shop.id)) {
      setValue("shopIds", [...current, result.shop.id], { shouldValidate: true, shouldDirty: true });
    }
    void queryClient.invalidateQueries({ queryKey: MY_SHOPS_KEY });
  }

  const submit = handleSubmit(async (values) => {
    const text = cleanQuery(values.q);
    // What this sentence says replaces what the last one said.
    let next: SearchFormValues = {
      ...values,
      q: text,
      minPrice: undefined,
      includeBrands: [],
      excludeBrands: [],
      mustHave: [],
      label: undefined,
      ai: undefined,
    };
    setUnderstanding(true);
    try {
      const read = await understandSearch(text);
      const categoryName = categoriesQuery.data?.find((category) => category.id === read.category_id)?.name;
      const hasConstraints =
        read.category_id !== null ||
        read.min_price !== null ||
        read.max_price !== null ||
        read.include_brands.length + read.exclude_brands.length + read.must_have.length > 0;
      const words = read.text ?? categoryName ?? text;
      next = {
        ...next,
        // The product words are searched; the sentence stays as the label.
        q: words,
        categoryId: read.category_id ?? values.categoryId,
        maxPrice: read.max_price !== null ? Number(read.max_price) : values.maxPrice,
        minPrice: read.min_price !== null ? Number(read.min_price) : undefined,
        includeBrands: read.include_brands,
        excludeBrands: read.exclude_brands,
        mustHave: read.must_have,
        label: hasConstraints || words !== text ? text : undefined,
        ai: read.source === "ai",
      };
    } catch {
      // Not understood: the raw text is searched and the server's price parser reads it.
    } finally {
      setUnderstanding(false);
    }
    // Submitting always runs a new search (a new row in the history),
    // even with the same words and filters as the one on screen.
    queryClient.removeQueries({ queryKey: searchQueryKeys.run(requestKey(toRequest(next))) });
    router.push(`/search?${toSearchParams({ ...next, id: null }).toString()}`);
  });

  const spendable = summaryQuery.data?.spendable_now;
  const spendableNumber = spendable === undefined ? NaN : Number(spendable);
  const amountHelp = Number.isFinite(spendableNumber)
    ? spendableNumber > 0
      ? `Empty = what you can spend now (${formatDt(spendableNumber)})`
      : "Empty = no price limit (you have nothing to spend now)"
    : "Empty = no price limit";

  const amountId = `${ids}-amount`;
  const categoryId = `${ids}-category`;
  const filtersId = `${ids}-filters`;
  const shopsLegendId = `${ids}-shops`;

  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card md:p-6">
      <h2 className="font-display text-heading-3 text-ink">What are you looking for?</h2>
      <p className="mt-1 text-small text-muted">
        Describe it in your own words, with a price if you like: &ldquo;laptop for programming under 2000 DT&rdquo;.
      </p>

      <form role="search" onSubmit={submit} noValidate className="mt-4 flex flex-col gap-4">
        <div className="flex flex-col gap-3 lg:flex-row">
          <div className="flex min-w-0 flex-1 flex-col gap-3 sm:flex-row">
            <label htmlFor="search-page-input" className="sr-only">
              Search products
            </label>
            <div className="relative min-w-0 flex-1">
              <SearchIcon className="pointer-events-none absolute left-4 top-1/2 size-5 -translate-y-1/2 text-muted" />
              <input
                id="search-page-input"
                type="search"
                maxLength={500}
                placeholder="e.g. Laptop for programming under 2,000 DT"
                aria-invalid={errors.q ? true : undefined}
                className={`${FIELD} pl-12`}
                {...register("q")}
              />
            </div>
            <Button type="submit" className="sm:w-36" disabled={!q.trim() || understanding}>
              {understanding ? "Understanding…" : "Search"}
            </Button>
          </div>
          <div
            aria-disabled="true"
            title="Search by photo is coming soon"
            className="flex h-12 shrink-0 items-center gap-3 rounded-md border border-dashed border-line bg-page px-4 text-ink-secondary lg:w-56"
          >
            <CameraIcon className="size-5" />
            <span className="flex flex-col leading-tight">
              <span className="text-small font-semibold">Search by photo</span>
              <span className="text-small text-muted">Coming soon</span>
            </span>
          </div>
        </div>

        <button
          type="button"
          aria-expanded={filtersOpen}
          aria-controls={filtersId}
          onClick={() => setFiltersOpen((open) => !open)}
          className="flex h-11 items-center justify-between rounded-md border border-line px-4 text-small font-semibold text-ink hover:bg-page sm:hidden"
        >
          <span>Filters</span>
          <ChevronDownIcon className={`size-5 transition-transform ${filtersOpen ? "rotate-180" : ""}`} />
        </button>

        <div id={filtersId} className={`${filtersOpen ? "flex" : "hidden"} flex-col gap-5 sm:flex [&>*]:shrink-0`}>
          {/* 1. New products or products already found */}
          <fieldset className="min-w-0">
            <legend className="text-small font-semibold text-ink">What to search</legend>
            <div className="mt-2 grid gap-3 sm:grid-cols-2">
              {(
                [
                  { value: "new", title: "New products", text: "Search the shops now" },
                  { value: "existing", title: "Products already found", text: "Search what BuyRight already has" },
                ] as const
              ).map((option) => (
                <label key={option.value} className="relative block cursor-pointer">
                  <input type="radio" value={option.value} className="peer sr-only" {...register("mode")} />
                  <span className="flex min-h-16 items-center gap-3 rounded-md border border-line bg-surface px-4 py-3 transition-colors hover:bg-page peer-checked:border-primary peer-checked:bg-selected peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus">
                    <span
                      aria-hidden="true"
                      className={`flex size-5 shrink-0 items-center justify-center rounded-pill border-2 ${mode === option.value ? "border-primary bg-primary text-on-primary" : "border-line"}`}
                    >
                      {mode === option.value ? <CheckIcon className="size-3" /> : null}
                    </span>
                    <span className="flex min-w-0 flex-col leading-tight">
                      <span className="text-body font-semibold text-ink">{option.title}</span>
                      <span className="text-small text-muted">{option.text}</span>
                    </span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <div className="grid gap-5 sm:grid-cols-2">
            {/* 2. Money */}
            <div className="min-w-0">
              <FieldLabel htmlFor={amountId}>Amount (DT)</FieldLabel>
              <input
                id={amountId}
                type="number"
                inputMode="decimal"
                min={0}
                step="any"
                placeholder="e.g. 2000"
                aria-invalid={errors.maxPrice ? true : undefined}
                aria-describedby={`${amountId}-help ${amountId}-error`}
                className={`${FIELD} mt-1`}
                {...register("maxPrice", {
                  setValueAs: (value) => (value === "" || value === null || value === undefined ? undefined : Number(value)),
                })}
              />
              <p id={`${amountId}-help`} className="mt-1 text-small text-muted">
                {amountHelp}
              </p>
              <FieldError id={`${amountId}-error`} message={errors.maxPrice?.message} />
            </div>

            {/* 3. Category */}
            <div className="min-w-0">
              <FieldLabel htmlFor={categoryId}>Category</FieldLabel>
              <select
                key={categoriesQuery.data ? "ready" : "loading"}
                id={categoryId}
                className={`${FIELD} mt-1`}
                {...register("categoryId", {
                  setValueAs: (value) => (value === "" || value === null || value === undefined ? undefined : Number(value)),
                })}
              >
                <option value="">All categories</option>
                {(categoriesQuery.data ?? []).map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* 4. Shops */}
          <div role="group" aria-labelledby={shopsLegendId} aria-describedby={`${shopsLegendId}-error`} className="min-w-0">
            <p id={shopsLegendId} className="text-small font-semibold text-ink">
              Shops
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {shops.length === 0 ? (
                <p className="text-small text-muted">{shopsQuery.isPending ? "Loading shops…" : "No shop is available right now."}</p>
              ) : (
                shops.map((shop) => {
                  const checked = selectedShops.includes(shop.id);
                  return (
                    <label key={shop.id} className="relative cursor-pointer">
                      <input type="checkbox" checked={checked} onChange={() => toggleShop(shop.id)} className="peer sr-only" />
                      <span
                        className={`inline-flex min-h-10 items-center gap-2 rounded-pill border px-4 text-small font-semibold transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus ${
                          checked ? "border-primary bg-selected text-ink" : "border-line bg-surface text-ink-secondary hover:bg-page"
                        }`}
                      >
                        <span
                          aria-hidden="true"
                          className={`flex size-4 items-center justify-center rounded-sm border ${checked ? "border-primary bg-primary text-on-primary" : "border-line"}`}
                        >
                          {checked ? <CheckIcon className="size-3" /> : null}
                        </span>
                        {shop.name}
                      </span>
                    </label>
                  );
                })
              )}
            </div>
            <FieldError id={`${shopsLegendId}-error`} message={errors.shopIds?.message} />
            {mode === "new" ? (
              <p className="mt-2 text-small text-muted">
                Up to 3 shops are read live for each search. The others are listed after the search, and their saved products are still shown.
              </p>
            ) : null}
            <details className="mt-3 block rounded-md border border-line px-4 py-3">
              <summary className="cursor-pointer text-small font-semibold text-primary">Add a shop by link</summary>
              <AddShopLink className="mt-3" label="Shop website" onAdded={handleShopAdded} />
            </details>
          </div>

          {/* Match */}
          <div className="grid gap-4 sm:grid-cols-2">
            <fieldset className="min-w-0">
              <legend className="text-small font-semibold text-ink">Match</legend>
              <div className="mt-2 inline-flex rounded-md border border-line bg-page p-1">
                {(
                  [
                    { value: "similar", label: "Similar" },
                    { value: "exact", label: "Exact" },
                  ] as const
                ).map((option) => (
                  <label key={option.value} className="relative cursor-pointer">
                    <input type="radio" value={option.value} className="peer sr-only" {...register("match")} />
                    <span
                      className={`flex min-h-10 min-w-24 items-center justify-center rounded-sm px-4 text-small font-semibold transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-focus ${
                        match === option.value ? "bg-surface text-ink shadow-card" : "text-ink-secondary hover:text-ink"
                      }`}
                    >
                      {option.label}
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
            {match === "similar" ? (
              <div className="min-w-0">
                <div className="flex items-center justify-between gap-3">
                  <FieldLabel htmlFor={`${ids}-sim`}>How close</FieldLabel>
                  <span className="text-small font-semibold text-ink">{(similarity ?? 0).toFixed(2)}</span>
                </div>
                <input
                  id={`${ids}-sim`}
                  type="range"
                  min={MIN_SIMILARITY}
                  max={MAX_SIMILARITY}
                  step={0.05}
                  value={similarity ?? 0.5}
                  onChange={(event) => setValue("minSimilarity", Number(event.target.value), { shouldDirty: true })}
                  className="mt-2 h-10 w-full accent-primary"
                />
                <div className="flex justify-between text-small text-muted">
                  <span>Broad</span>
                  <span>Close</span>
                </div>
              </div>
            ) : null}
          </div>
        </div>
        <FieldError id={`${ids}-q-error`} message={errors.q?.message} />
      </form>
    </section>
  );
}

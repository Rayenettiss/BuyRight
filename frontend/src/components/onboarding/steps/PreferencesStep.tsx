"use client";

import { useEffect, useState } from "react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { CheckIcon, ChevronDownIcon } from "@/components/ui/icons";
import {
  getCategories,
  getMyShops,
  getPastPurchases,
  getPreferences,
  getSupportedShops,
  saveShopping,
} from "@/lib/api/onboarding";
import { toInput } from "@/lib/onboarding/format";
import {
  preferencesSchema,
  type PreferencesInput,
  type PreferencesValues,
} from "@/lib/onboarding/schemas";
import type { StepProps } from "@/lib/onboarding/types";
import {
  Chip,
  FieldError,
  Panel,
  ROW_INPUT_CLASS,
  ROW_NAME_CLASS,
  RemoveRowButton,
  RowList,
  SectionLabel,
  StepFooter,
  StepLoadState,
  StepShell,
  firstRowError,
} from "../ui";

const EMPTY_PRODUCT = { label: "", price_min: "", price_max: "" };
const EMPTY_PURCHASE = { label: "", amount: "" };

type SupportedShop = { id: number; name: string; domain: string; is_active: boolean };

function cleanHost(host: string): string {
  return host.trim().toLowerCase().replace(/^www\./, "");
}

/** Finds the supported shop a pasted link belongs to (mytek.tn/... -> Mytek). */
function matchShop(link: string, shops: SupportedShop[]): SupportedShop | undefined {
  let host: string;
  try {
    host = cleanHost(new URL(link.includes("://") ? link.trim() : `https://${link.trim()}`).hostname);
  } catch {
    return undefined;
  }
  return shops.find((shop) => {
    const domain = cleanHost(shop.domain);
    return host === domain || host.endsWith(`.${domain}`);
  });
}

export function PreferencesStep({ onComplete, onBack, onSkip }: StepProps) {
  const queryClient = useQueryClient();
  const [submitError, setSubmitError] = useState("");
  const [shopLink, setShopLink] = useState("");
  const [shopLinkMessage, setShopLinkMessage] = useState("");
  const [extraInput, setExtraInput] = useState("");
  const [extraMessage, setExtraMessage] = useState("");

  const categoriesQuery = useQuery({ queryKey: ["catalog", "categories"], queryFn: getCategories });
  const shopsQuery = useQuery({ queryKey: ["catalog", "shops"], queryFn: getSupportedShops });
  const preferencesQuery = useQuery({ queryKey: ["onboarding", "preferences"], queryFn: getPreferences });
  const myShopsQuery = useQuery({ queryKey: ["onboarding", "my-shops"], queryFn: getMyShops });
  const pastQuery = useQuery({ queryKey: ["onboarding", "past-purchases"], queryFn: getPastPurchases });
  const queries = [categoriesQuery, shopsQuery, preferencesQuery, myShopsQuery, pastQuery];

  const {
    control,
    register,
    handleSubmit,
    setValue,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<PreferencesInput, unknown, PreferencesValues>({
    resolver: zodResolver(preferencesSchema),
    defaultValues: { categories: [], new_categories: [], wanted_products: [], past_purchases: [], shop_ids: [] },
  });

  const products = useFieldArray({ control, name: "wanted_products" });
  const purchases = useFieldArray({ control, name: "past_purchases" });

  // Pre-fill once everything the user saved before is loaded.
  useEffect(() => {
    const preferences = preferencesQuery.data;
    const myShops = myShopsQuery.data;
    const past = pastQuery.data;
    if (!preferences || !myShops || !past) return;

    reset({
      categories: preferences.categories.map((category) => category.id),
      new_categories: [],
      wanted_products: preferences.wanted_products.map((product) => ({
        label: product.label,
        price_min: toInput(product.price_min),
        price_max: toInput(product.price_max),
      })),
      past_purchases: past.items.map((item) => ({ label: item.label, amount: toInput(item.amount) })),
      shop_ids: myShops.shop_ids,
    });
  }, [preferencesQuery.data, myShopsQuery.data, pastQuery.data, reset]);

  const watchedCategories = useWatch({ control, name: "categories" });
  const watchedShops = useWatch({ control, name: "shop_ids" });
  const watchedExtra = useWatch({ control, name: "new_categories" });
  const selectedCategories = watchedCategories ?? [];
  const extraCategories = watchedExtra ?? [];
  const selectedShops = watchedShops ?? [];

  function toggleIn(list: number[], id: number) {
    return list.includes(id) ? list.filter((item) => item !== id) : [...list, id];
  }

  const supportedShops = (shopsQuery.data ?? []).filter((shop) => shop.is_active);

  function addOtherCategory() {
    const name = extraInput.split(/\s+/).filter(Boolean).join(" ");
    if (!name) return;
    if (name.length < 2 || name.length > 60) {
      setExtraMessage("Use between 2 and 60 characters.");
      return;
    }
    const existing = (categoriesQuery.data ?? []).find(
      (category) => category.name.toLowerCase() === name.toLowerCase(),
    );
    if (existing) {
      if (!selectedCategories.includes(existing.id)) {
        setValue("categories", [...selectedCategories, existing.id], { shouldValidate: true });
      }
      setExtraMessage(`${existing.name} is already in the list, so we selected it.`);
    } else if (extraCategories.some((item) => item.toLowerCase() === name.toLowerCase())) {
      setExtraMessage(`${name} is already added.`);
    } else if (extraCategories.length >= 10) {
      setExtraMessage("You can add up to 10 new categories at a time.");
      return;
    } else {
      setValue("new_categories", [...extraCategories, name], { shouldValidate: true });
      setExtraMessage("");
    }
    setExtraInput("");
  }

  function addShopFromLink() {
    if (!shopLink.trim()) return;
    const shop = matchShop(shopLink, supportedShops);
    if (!shop) {
      setShopLinkMessage("We don't support this shop yet. Pick one from the list above.");
      return;
    }
    if (!selectedShops.includes(shop.id)) {
      setValue("shop_ids", [...selectedShops, shop.id], { shouldValidate: true });
    }
    setShopLinkMessage(`${shop.name} added.`);
    setShopLink("");
  }

  async function onSubmit(values: PreferencesValues) {
    setSubmitError("");
    try {
      // One request: categories, wanted products, shops and past purchases are
      // all saved, or none of them (PUT replaces the full lists).
      await saveShopping({
        categories: values.categories,
        new_categories: values.new_categories,
        wanted_products: values.wanted_products.map((product) => ({
          label: product.label,
          category_id: null,
          price_min: product.price_min,
          price_max: product.price_max,
        })),
        shop_ids: values.shop_ids,
        past_purchases: values.past_purchases,
      });
      await queryClient.invalidateQueries({ queryKey: ["onboarding"] });
      await queryClient.invalidateQueries({ queryKey: ["catalog", "categories"] });
      // The list only shows the user's categories and shops, and a change of
      // either starts a new scan (after the first one): refresh both.
      void queryClient.invalidateQueries({ queryKey: ["products"] });
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      onComplete();
    } catch {
      setSubmitError("Unable to save your shopping preferences. Please try again.");
    }
  }

  if (queries.some((query) => query.isPending || query.isError)) {
    return (
      <StepLoadState
        failed={queries.some((query) => query.isError)}
        onRetry={() => queries.forEach((query) => void query.refetch())}
      />
    );
  }

  const categories = categoriesQuery.data ?? [];

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate>
      <StepShell
        title="What do you want to buy?"
        subtitle="Pick what interests you and the shops you use. We'll scan them for products that fit."
        error={submitError}
        aside={
          <Panel>
            <h3 className="text-heading-3 text-ink">Shops you buy from</h3>
            <p className="mt-1 text-small text-ink-secondary">
              We can scan these shops for products that fit you.
            </p>

            <p className="mt-5 text-label text-muted uppercase">Pick your shops</p>
            {supportedShops.length === 0 ? (
              <p className="mt-3 text-small text-muted">No shops are available yet, so there is nothing to scan. Please try again later.</p>
            ) : (
              <ul className="mt-3 flex flex-col gap-3">
                {supportedShops.map((shop) => {
                  const selected = selectedShops.includes(shop.id);
                  return (
                    <li key={shop.id}>
                      <button
                        type="button"
                        role="checkbox"
                        aria-checked={selected}
                        onClick={() =>
                          setValue("shop_ids", toggleIn(selectedShops, shop.id), { shouldValidate: true })
                        }
                        className={`flex w-full items-center gap-3 rounded-md border px-4 py-3 text-left transition-colors ${
                          selected
                            ? "border-primary-hover bg-selected"
                            : "border-line bg-surface hover:border-primary"
                        }`}
                      >
                        <span
                          className={`flex size-5 shrink-0 items-center justify-center rounded-[4px] border ${
                            selected ? "border-primary-hover bg-primary-hover text-on-primary" : "border-muted"
                          }`}
                        >
                          {selected ? <CheckIcon className="size-3.5" /> : null}
                        </span>
                        <span className={`min-w-0 flex-1 truncate text-body ${selected ? "font-semibold text-ink" : "text-ink-secondary"}`}>
                          {shop.name}
                        </span>
                        <span className="max-w-[55%] shrink-0 truncate font-mono text-small text-muted" title={shop.domain}>{shop.domain}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            <div className="mt-3">
              <FieldError message={errors.shop_ids?.message} />
            </div>
            <p className="mt-6 text-label text-muted uppercase">Shop not in the list?</p>
            <div className="mt-3 flex gap-3">
              <label htmlFor="shop_link" className="sr-only">
                Paste a shop link
              </label>
              <input
                id="shop_link"
                value={shopLink}
                onChange={(event) => {
                  setShopLink(event.target.value);
                  setShopLinkMessage("");
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    addShopFromLink();
                  }
                }}
                placeholder="Paste a shop link"
                className="h-11 min-w-0 flex-1 rounded-sm border border-line bg-card px-3 text-small text-ink placeholder:text-muted focus-visible:outline-2 focus-visible:outline-focus"
              />
              <button
                type="button"
                onClick={addShopFromLink}
                className="h-11 shrink-0 rounded-sm border border-primary-hover px-5 text-small font-semibold text-primary-hover hover:bg-selected"
              >
                Add
              </button>
            </div>
            {shopLinkMessage ? (
              <p className="mt-2 text-small text-ink-secondary" role="status">
                {shopLinkMessage}
              </p>
            ) : null}

          </Panel>
        }
        footer={<StepFooter onBack={onBack} onSkip={onSkip} submitting={isSubmitting} />}
      >
        <section className="flex flex-col gap-3">
          <SectionLabel>What are you interested in?</SectionLabel>
          <div className="flex flex-wrap gap-3" role="group" aria-label="Categories">
            {categories.map((category) => (
              <Chip
                key={category.id}
                selected={selectedCategories.includes(category.id)}
                onClick={() =>
                  setValue("categories", toggleIn(selectedCategories, category.id), { shouldValidate: true })
                }
              >
                {category.name}
              </Chip>
            ))}
            {extraCategories.map((name) => (
              <Chip
                key={`new-${name}`}
                selected
                onClick={() =>
                  setValue(
                    "new_categories",
                    extraCategories.filter((item) => item !== name),
                    { shouldValidate: true },
                  )
                }
              >
                {name}
              </Chip>
            ))}
          </div>
          {categories.length === 0 && extraCategories.length === 0 ? (
            <p className="text-small text-muted">No categories yet. Add the first one below.</p>
          ) : null}
          <div className="flex gap-3">
            <label htmlFor="other_category" className="sr-only">
              Add another category
            </label>
            <input
              id="other_category"
              value={extraInput}
              maxLength={60}
              onChange={(event) => {
                setExtraInput(event.target.value);
                setExtraMessage("");
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  addOtherCategory();
                }
              }}
              placeholder="Not in the list? Add your own (e.g. Gaming chairs)"
              className={`${ROW_INPUT_CLASS} h-11 flex-1`}
            />
            <button
              type="button"
              onClick={addOtherCategory}
              className="h-11 shrink-0 rounded-sm border border-primary-hover px-5 text-small font-semibold text-primary-hover hover:bg-selected"
            >
              Add
            </button>
          </div>
          {extraMessage ? (
            <p className="text-small text-ink-secondary" role="status">
              {extraMessage}
            </p>
          ) : null}
          <FieldError message={errors.categories?.message} />
        </section>

        <section className="flex flex-col gap-3">
          <SectionLabel hint="optional">Products you want to buy</SectionLabel>
          <RowList addLabel="Add product" onAdd={() => products.append(EMPTY_PRODUCT)}>
            {products.fields.map((field, index) => {
              const rowError = firstRowError(errors.wanted_products?.[index]);
              return (
                <li key={field.id} className="px-2 py-1">
                  <div className="flex items-center gap-2">
                    <input
                      aria-label={`Product ${index + 1}`}
                      placeholder="What do you want? (e.g. Laptop)"
                      className={ROW_NAME_CLASS}
                      aria-invalid={errors.wanted_products?.[index]?.label ? true : undefined}
                      {...register(`wanted_products.${index}.label`)}
                    />
                    <input
                      aria-label={`Product ${index + 1} minimum price in DT`}
                      type="number"
                      inputMode="decimal"
                      min="0"
                      placeholder="min"
                      className={`${ROW_INPUT_CLASS} w-24 shrink-0 text-right`}
                      {...register(`wanted_products.${index}.price_min`)}
                    />
                    <span className="text-small text-muted">–</span>
                    <input
                      aria-label={`Product ${index + 1} maximum price in DT`}
                      type="number"
                      inputMode="decimal"
                      min="0"
                      placeholder="max"
                      className={`${ROW_INPUT_CLASS} w-24 shrink-0 text-right`}
                      aria-invalid={errors.wanted_products?.[index]?.price_max ? true : undefined}
                      {...register(`wanted_products.${index}.price_max`)}
                    />
                    <span className="text-small text-ink">DT</span>
                    <RemoveRowButton label={`Remove product ${index + 1}`} onClick={() => products.remove(index)} />
                  </div>
                  {rowError ? <p className="px-2 pb-2 text-small text-signal-over">{rowError}</p> : null}
                </li>
              );
            })}
          </RowList>
        </section>

        <details
          className="group overflow-hidden rounded-md border border-line bg-surface"
          open={purchases.fields.length > 0 ? true : undefined}
        >
          <summary className="flex cursor-pointer list-none items-center gap-4 px-4 py-3">
            <span className="text-small font-semibold text-ink">Products you already bought</span>
            <span className="text-small text-muted">optional</span>
            <ChevronDownIcon className="ml-auto size-5 text-ink transition-transform group-open:rotate-180" />
          </summary>
          <div className="border-t border-line p-3">
            <RowList addLabel="Add a past purchase" onAdd={() => purchases.append(EMPTY_PURCHASE)}>
              {purchases.fields.map((field, index) => {
                const rowError = firstRowError(errors.past_purchases?.[index]);
                return (
                  <li key={field.id} className="px-2 py-1">
                    <div className="flex items-center gap-2">
                      <input
                        aria-label={`Past purchase ${index + 1}`}
                        placeholder="What did you buy? (e.g. Phone)"
                        className={ROW_NAME_CLASS}
                        aria-invalid={errors.past_purchases?.[index]?.label ? true : undefined}
                        {...register(`past_purchases.${index}.label`)}
                      />
                      <input
                        aria-label={`Past purchase ${index + 1} price in DT`}
                        type="number"
                        inputMode="decimal"
                        min="0"
                        placeholder="price"
                        className={`${ROW_INPUT_CLASS} w-28 shrink-0 text-right`}
                        {...register(`past_purchases.${index}.amount`)}
                      />
                      <span className="text-small text-ink">DT</span>
                      <RemoveRowButton
                        label={`Remove past purchase ${index + 1}`}
                        onClick={() => purchases.remove(index)}
                      />
                    </div>
                    {rowError ? <p className="px-2 pb-2 text-small text-signal-over">{rowError}</p> : null}
                  </li>
                );
              })}
            </RowList>
          </div>
        </details>
      </StepShell>
    </form>
  );
}
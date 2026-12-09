"use client";

import { useEffect, useRef, useState } from "react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { AddShopLink } from "@/components/shops/AddShopLink";
import { CheckIcon, ChevronDownIcon } from "@/components/ui/icons";
import {
  getCategories,
  getMyShops,
  getPastPurchases,
  getPreferences,
  saveShopping,
} from "@/lib/api/onboarding";
import { SHOPS_KEY, getSupportedShops, type ShopLinkResult } from "@/lib/api/shops";
import { toInput } from "@/lib/onboarding/format";
import {
  preferencesSchema,
  type PreferencesInput,
  type PreferencesValues,
} from "@/lib/onboarding/schemas";
import type { StepProps } from "@/lib/onboarding/types";
import {
  Chip,
  EditFooter,
  FieldError,
  Panel,
  ROW_INPUT_CLASS,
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

/** Name field of a row: on a small screen it takes the whole line and the amounts wrap under it. */
const WRAP_NAME_CLASS = `${ROW_INPUT_CLASS} min-w-0 flex-1 basis-full font-semibold sm:basis-0`;

const byId = (a: number, b: number) => a - b;

/** The ids of a list with one added or removed, always in the same order (so the form's dirty check is stable). */
function toggleIn(list: number[], id: number) {
  return (list.includes(id) ? list.filter((item) => item !== id) : [...list, id]).sort(byId);
}

export function PreferencesStep({ onComplete, onBack, onSkip, editing = false }: StepProps) {
  const queryClient = useQueryClient();
  const [submitError, setSubmitError] = useState("");
  // The shops the server has saved for this user (the form's baseline for shop_ids).
  const savedShops = useRef<number[]>([]);
  const [extraInput, setExtraInput] = useState("");
  const [extraMessage, setExtraMessage] = useState("");

  const categoriesQuery = useQuery({ queryKey: ["catalog", "categories"], queryFn: getCategories });
  const shopsQuery = useQuery({ queryKey: SHOPS_KEY, queryFn: getSupportedShops });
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
    resetField,
    getValues,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<PreferencesInput, unknown, PreferencesValues>({
    resolver: zodResolver(preferencesSchema),
    defaultValues: { categories: [], new_categories: [], wanted_products: [], past_purchases: [], shop_ids: [] },
  });

  // shop_ids is set with setValue and read with useWatch, never through an input.
  // Registering it (on every render: reset() forgets registrations) lets resetField
  // move its saved baseline when a shop is added by link.
  register("shop_ids");

  const products = useFieldArray({ control, name: "wanted_products" });
  const purchases = useFieldArray({ control, name: "past_purchases" });

  // Pre-fill once everything the user saved before is loaded.
  useEffect(() => {
    const preferences = preferencesQuery.data;
    const myShops = myShopsQuery.data;
    const past = pastQuery.data;
    if (!preferences || !myShops || !past) return;

    savedShops.current = [...myShops.shop_ids].sort(byId);
    reset({
      categories: preferences.categories.map((category) => category.id).sort(byId),
      new_categories: [],
      wanted_products: preferences.wanted_products.map((product) => ({
        label: product.label,
        price_min: toInput(product.price_min),
        price_max: toInput(product.price_max),
      })),
      past_purchases: past.items.map((item) => ({ label: item.label, amount: toInput(item.amount) })),
      shop_ids: savedShops.current,
    });
  }, [preferencesQuery.data, myShopsQuery.data, pastQuery.data, reset]);

  const watchedCategories = useWatch({ control, name: "categories" });
  const watchedShops = useWatch({ control, name: "shop_ids" });
  const watchedExtra = useWatch({ control, name: "new_categories" });
  const selectedCategories = watchedCategories ?? [];
  const extraCategories = watchedExtra ?? [];
  const selectedShops = watchedShops ?? [];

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
        setValue("categories", [...selectedCategories, existing.id].sort(byId), { shouldValidate: true, shouldDirty: true });
      }
      setExtraMessage(`${existing.name} is already in the list, so we selected it.`);
    } else if (extraCategories.some((item) => item.toLowerCase() === name.toLowerCase())) {
      setExtraMessage(`${name} is already added.`);
    } else if (extraCategories.length >= 10) {
      setExtraMessage("You can add up to 10 new categories at a time.");
      return;
    } else {
      setValue("new_categories", [...extraCategories, name], { shouldValidate: true, shouldDirty: true });
      setExtraMessage("");
    }
    setExtraInput("");
  }

  /**
   * The server already saved this shop for the user. Make it part of the saved
   * baseline (so Discard keeps it) and select it, without losing other edits.
   */
  function handleShopAdded(result: ShopLinkResult) {
    const id = result.shop.id;
    const baseline = [...new Set([...savedShops.current, id])].sort(byId);
    const current = [...new Set([...(getValues("shop_ids") ?? []), id])].sort(byId);
    savedShops.current = baseline;
    resetField("shop_ids", { defaultValue: baseline });
    setValue("shop_ids", current, { shouldDirty: true, shouldValidate: true });
  }

  async function onSubmit(values: PreferencesValues) {
    setSubmitError("");
    try {
      // One request: categories, wanted products, shops and past purchases are
      // all saved, or none of them (PUT replaces the full lists).
      const saved = await saveShopping({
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
      void queryClient.invalidateQueries({ queryKey: ["search", "page"] });
      void queryClient.invalidateQueries({ queryKey: ["wishlist"] });
      onComplete({ rescan: saved?.rescan?.status });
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
        title={editing ? "Shopping preferences" : "What do you want to buy?"}
        subtitle={
          editing
            ? "Change what you want to buy and the shops we read. Changing shops, categories or wanted products starts a new scan."
            : "Pick what interests you and the shops you use. We'll scan them for products that fit."
        }
        error={submitError}
        aside={
          <Panel>
            <h3 className="text-heading-3 text-ink">Shops you buy from</h3>
            <p className="mt-1 text-small text-ink-secondary">
              We can scan these shops for products that fit you.
            </p>

            <p id="pick-shops-label" className="mt-5 text-label text-muted uppercase">
              Pick your shops
            </p>
            {supportedShops.length === 0 ? (
              <p className="mt-3 text-small text-muted">No shops are available yet, so there is nothing to scan. Please try again later.</p>
            ) : (
              <div
                role="group"
                aria-labelledby="pick-shops-label"
                aria-describedby={errors.shop_ids?.message ? "shop-ids-error" : undefined}
              >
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
                          setValue("shop_ids", toggleIn(selectedShops, shop.id), { shouldValidate: true, shouldDirty: true })
                        }
                        className={`flex w-full items-center gap-3 rounded-md border px-4 py-3 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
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
              </div>
            )}
            <div className="mt-3">
              <FieldError id="shop-ids-error" message={errors.shop_ids?.message} />
            </div>
            <AddShopLink className="mt-6" onAdded={handleShopAdded} />
          </Panel>
        }
        footer={
          editing ? (
            <EditFooter submitting={isSubmitting} dirty={isDirty} onDiscard={() => reset()} />
          ) : (
            <StepFooter onBack={onBack} onSkip={onSkip} submitting={isSubmitting} />
          )
        }
      >
        <section className="flex flex-col gap-3">
          <SectionLabel>What are you interested in?</SectionLabel>
          <div
            className="flex flex-wrap gap-3"
            role="group"
            aria-label="Categories"
            aria-describedby={errors.categories?.message ? "categories-error" : undefined}
          >
            {categories.map((category) => (
              <Chip
                key={category.id}
                selected={selectedCategories.includes(category.id)}
                onClick={() =>
                  setValue("categories", toggleIn(selectedCategories, category.id), { shouldValidate: true, shouldDirty: true })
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
                    { shouldValidate: true, shouldDirty: true },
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
          <FieldError id="categories-error" message={errors.categories?.message} />
        </section>

        <section className="flex flex-col gap-3">
          <SectionLabel hint="optional">Products you want to buy</SectionLabel>
          <RowList addLabel="Add product" onAdd={() => products.append(EMPTY_PRODUCT)}>
            {products.fields.map((field, index) => {
              const rowError = firstRowError(errors.wanted_products?.[index]);
              return (
                <li key={field.id} className="px-2 py-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      aria-label={`Product ${index + 1}`}
                      placeholder="What do you want? (e.g. Laptop)"
                      className={WRAP_NAME_CLASS}
                      aria-invalid={errors.wanted_products?.[index]?.label ? true : undefined}
                      aria-describedby={rowError ? `product-${index}-error` : undefined}
                      {...register(`wanted_products.${index}.label`)}
                    />
                    <input
                      aria-label={`Product ${index + 1} minimum price in DT`}
                      type="number"
                      inputMode="decimal"
                      min="0"
                      placeholder="min"
                      className={`${ROW_INPUT_CLASS} w-24 shrink-0 text-right`}
                      aria-invalid={errors.wanted_products?.[index]?.price_min ? true : undefined}
                      aria-describedby={rowError ? `product-${index}-error` : undefined}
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
                      aria-describedby={rowError ? `product-${index}-error` : undefined}
                      {...register(`wanted_products.${index}.price_max`)}
                    />
                    <span className="text-small text-ink">DT</span>
                    <RemoveRowButton label={`Remove product ${index + 1}`} onClick={() => products.remove(index)} />
                  </div>
                  {rowError ? (
                    <p id={`product-${index}-error`} className="px-2 pb-2 text-small text-signal-over">
                      {rowError}
                    </p>
                  ) : null}
                </li>
              );
            })}
          </RowList>
        </section>

        <details
          className="group overflow-hidden rounded-md border border-line bg-surface"
          open={purchases.fields.length > 0 ? true : undefined}
        >
          <summary className="flex cursor-pointer list-none items-center gap-4 px-4 py-3 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus">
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
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        aria-label={`Past purchase ${index + 1}`}
                        placeholder="What did you buy? (e.g. Phone)"
                        className={WRAP_NAME_CLASS}
                        aria-invalid={errors.past_purchases?.[index]?.label ? true : undefined}
                        aria-describedby={rowError ? `purchase-${index}-error` : undefined}
                        {...register(`past_purchases.${index}.label`)}
                      />
                      <input
                        aria-label={`Past purchase ${index + 1} price in DT`}
                        type="number"
                        inputMode="decimal"
                        min="0"
                        placeholder="price"
                        className={`${ROW_INPUT_CLASS} w-28 shrink-0 text-right`}
                        aria-invalid={errors.past_purchases?.[index]?.amount ? true : undefined}
                        aria-describedby={rowError ? `purchase-${index}-error` : undefined}
                        {...register(`past_purchases.${index}.amount`)}
                      />
                      <span className="text-small text-ink">DT</span>
                      <RemoveRowButton
                        label={`Remove past purchase ${index + 1}`}
                        onClick={() => purchases.remove(index)}
                      />
                    </div>
                    {rowError ? (
                      <p id={`purchase-${index}-error`} className="px-2 pb-2 text-small text-signal-over">
                        {rowError}
                      </p>
                    ) : null}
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
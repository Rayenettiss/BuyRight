"use client";

import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { isApiError, networkError } from "@/lib/api/errors";
import { SHOPS_KEY, addShopLink, shopLinkMessage, type ShopLinkResult } from "@/lib/api/shops";

interface AddShopLinkProps {
  /** The shop was added (or was already known) and is now in the user's shops. */
  onAdded?: (result: ShopLinkResult) => void;
  label?: string;
  className?: string;
}

/**
 * "Shop not in the list?": paste a shop's web address. The server checks it (a
 * known shop is just added; a new one is read for a few pages, up to 20 s).
 * Not a <form>, so it can sit inside another form: Enter submits it, not the page.
 */
export function AddShopLink({ onAdded, label = "Shop not in the list?", className = "" }: AddShopLinkProps) {
  const queryClient = useQueryClient();
  const ids = useId();
  const inputId = `${ids}-link`;
  const hintId = `${ids}-hint`;
  const statusId = `${ids}-status`;
  const errorId = `${ids}-error`;

  const [link, setLink] = useState("");
  const [clientError, setClientError] = useState("");
  const [success, setSuccess] = useState("");

  const mutation = useMutation({
    mutationFn: addShopLink,
    onSuccess: (result) => {
      setSuccess(shopLinkMessage(result));
      setLink("");
      void queryClient.invalidateQueries({ queryKey: SHOPS_KEY });
      void queryClient.invalidateQueries({ queryKey: ["products"] });
      void queryClient.invalidateQueries({ queryKey: ["search", "page"] });
      onAdded?.(result);
    },
  });

  const pending = mutation.isPending;
  const serverError = mutation.isError
    ? isApiError(mutation.error)
      ? mutation.error.message
      : networkError().message
    : "";
  const error = clientError || serverError;

  function submit() {
    if (pending) return;
    setSuccess("");
    const value = link.trim();
    if (!value) {
      mutation.reset();
      setClientError("Paste a link to the shop's website.");
      return;
    }
    setClientError("");
    mutation.mutate(value);
  }

  const describedBy = [hintId, error ? errorId : null, statusId].filter(Boolean).join(" ");

  return (
    <div className={className}>
      <label htmlFor={inputId} className="text-label text-muted uppercase">
        {label}
      </label>
      <p id={hintId} className="mt-1 text-small text-muted">
        Paste a link to the shop&apos;s website. We read a few of its product pages to check it.
      </p>
      <div className="mt-3 flex flex-col gap-3 sm:flex-row">
        <input
          id={inputId}
          type="text"
          inputMode="url"
          autoComplete="url"
          spellCheck={false}
          value={link}
          readOnly={pending}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          onChange={(event) => {
            setLink(event.target.value);
            setClientError("");
            setSuccess("");
            if (mutation.isError) mutation.reset();
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              submit();
            }
          }}
          placeholder="https://www.myshop.tn"
          className="h-11 w-full min-w-0 rounded-sm border border-line bg-card px-3 sm:flex-1 text-small text-ink placeholder:text-muted hover:border-primary focus-visible:border-focus focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus aria-invalid:border-signal-over read-only:opacity-60"
        />
        <button
          type="button"
          onClick={submit}
          disabled={pending}
          aria-busy={pending}
          className="h-11 shrink-0 rounded-sm border border-primary-hover px-5 text-small font-semibold text-primary-hover hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:opacity-60"
        >
          {pending ? "Checking…" : "Add shop"}
        </button>
      </div>
      {/* Always in the page, so a screen reader announces the text when it changes. */}
      <p id={statusId} role="status" aria-live="polite" className={`mt-2 text-small ${success ? "font-medium text-signal-fits" : "text-ink-secondary"}`}>
        {pending ? "Checking the shop… This can take up to 20 seconds." : success}
      </p>
      {error ? (
        <p id={errorId} role="alert" className="mt-2 text-small font-medium text-signal-over">
          {error}
        </p>
      ) : null}
    </div>
  );
}

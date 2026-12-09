"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BellIcon } from "@/components/ui/icons";
import {
  getNotifications,
  getUnreadCount,
  markAllNotificationsRead,
  markNotificationRead,
  notificationKeys,
} from "@/lib/api/notifications";
import type { NotificationRead } from "@/types/notifications";

/** "5 min ago", "2 h ago", "3 days ago", else the date. */
function relativeDate(iso: string, now = Date.now()): string {
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return "Just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days} day${days === 1 ? "" : "s"} ago`;
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

/** The bell in the header: unread count, the latest notices, mark read (M7-03). */
export function NotificationBell() {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  // Closes on navigation, like the spend chip: it remembers the page it opened on.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === pathname;
  const close = () => setOpenOn(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const titleId = useId();

  const countQuery = useQuery({
    queryKey: notificationKeys.count,
    queryFn: getUnreadCount,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
  const unread = countQuery.data?.unread_count ?? 0;

  const listQuery = useQuery({
    queryKey: notificationKeys.list,
    queryFn: () => getNotifications(20),
    enabled: open,
    // Opening the popover always shows fresh notices.
    staleTime: 0,
    refetchOnMount: "always",
  });

  const refreshAll = () => queryClient.invalidateQueries({ queryKey: notificationKeys.all });
  const readOne = useMutation({ mutationFn: markNotificationRead, onSettled: refreshAll });
  const readAll = useMutation({ mutationFn: markAllNotificationsRead, onSettled: refreshAll });

  useEffect(() => {
    if (!open) return;
    panelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpenOn(null);
        buttonRef.current?.focus();
      }
    };
    const onPointer = (e: PointerEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpenOn(null);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  function openNotification(item: NotificationRead) {
    if (!item.read) readOne.mutate(item.id);
    close();
    if (item.link) router.push(item.link);
  }

  const items = listQuery.data?.items ?? [];

  return (
    <div
      ref={wrapRef}
      className="relative"
      onBlur={(e) => {
        if (open && !wrapRef.current?.contains(e.relatedTarget as Node | null)) close();
      }}
    >
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`Notifications, ${unread} unread`}
        onClick={() => setOpenOn(open ? null : pathname)}
        className="relative flex size-11 items-center justify-center rounded-pill text-ink-secondary transition-colors hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
      >
        <BellIcon className="size-6" />
        {unread > 0 ? (
          <span
            aria-hidden="true"
            className="absolute right-0.5 top-0.5 flex min-w-5 items-center justify-center rounded-pill bg-primary px-1 text-xs font-semibold leading-5 text-on-primary"
          >
            {unread > 99 ? "99+" : unread}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          id={panelId}
          ref={panelRef}
          role="dialog"
          aria-labelledby={titleId}
          tabIndex={-1}
          className="fixed inset-x-4 top-[4.75rem] z-20 rounded-lg sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:mt-2 sm:w-96 sm:max-w-[calc(100vw-2rem)] border border-line bg-surface shadow-raised focus:outline-none"
        >
          <div className="flex items-center justify-between gap-4 border-b border-line px-4 py-3">
            <p id={titleId} className="text-small font-semibold text-ink">
              Notifications
            </p>
            <button
              type="button"
              onClick={() => readAll.mutate()}
              disabled={unread === 0 || readAll.isPending}
              className="inline-flex min-h-10 items-center text-small font-semibold text-primary hover:underline disabled:cursor-not-allowed disabled:text-muted disabled:no-underline"
            >
              Mark all as read
            </button>
          </div>

          <div className="max-h-96 overflow-y-auto">
            {listQuery.isPending ? (
              <ul aria-label="Loading notifications" className="flex flex-col gap-3 p-4">
                {[0, 1, 2].map((i) => (
                  <li key={i} aria-hidden="true" className="flex flex-col gap-2">
                    <span className="block h-4 w-2/3 animate-pulse rounded-sm bg-selected" />
                    <span className="block h-3 w-full animate-pulse rounded-sm bg-selected" />
                  </li>
                ))}
              </ul>
            ) : listQuery.isError ? (
              <div role="alert" className="flex flex-col items-start gap-2 p-4 text-small">
                <p className="text-signal-over">Couldn&apos;t load notifications</p>
                <button
                  type="button"
                  onClick={() => listQuery.refetch()}
                  className="inline-flex min-h-10 items-center font-semibold text-primary hover:underline"
                >
                  Try again
                </button>
              </div>
            ) : items.length === 0 ? (
              <p className="p-4 text-small text-ink-secondary">
                No notifications yet. We&apos;ll tell you about price drops, restocks and your salary day.
              </p>
            ) : (
              <ul className="divide-y divide-line">
                {items.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => openNotification(item)}
                      className="flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-page focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus"
                    >
                      <span
                        aria-hidden="true"
                        className={`mt-1.5 size-2 shrink-0 rounded-pill ${item.read ? "bg-transparent" : "bg-primary"}`}
                      />
                      <span className="min-w-0 flex-1">
                        <span className={`block text-small text-ink ${item.read ? "font-medium" : "font-semibold"}`}>
                          {item.title}
                          {item.read ? null : <span className="sr-only"> (unread)</span>}
                        </span>
                        <span className="mt-0.5 block text-small text-ink-secondary">{item.body}</span>
                        <span className="mt-1 block text-small text-muted">{relativeDate(item.created_at)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="border-t border-line px-4 py-3 text-small font-semibold">
            <Link href="/settings?tab=notifications" onClick={close} className="inline-flex min-h-10 items-center text-ink-secondary hover:underline">
              Notification settings
            </Link>
          </div>
        </div>
      ) : null}
    </div>
  );
}

import { api } from "@/lib/api/client";
import { isApiError, networkError, toApiError } from "@/lib/api/errors";
import type {
  NotificationPage,
  NotificationRead,
  NotificationSettings,
  UnreadCount,
} from "@/types/notifications";

export const notificationKeys = {
  all: ["notifications"] as const,
  count: ["notifications", "count"] as const,
  list: ["notifications", "list"] as const,
  settings: ["notifications", "settings"] as const,
};

async function call<T>(
  request: () => Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  try {
    const { data, error, response } = await request();
    if (error) throw toApiError(error, response.status);
    if (data === undefined) throw networkError();
    return data;
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}

/** What the bell polls. The API also checks the wishlist for new price drops and restocks. */
export function getUnreadCount(): Promise<UnreadCount> {
  return call(() => api.GET("/api/v1/notifications/unread-count"));
}

/** The latest notices, newest first. */
export function getNotifications(pageSize = 20): Promise<NotificationPage> {
  return call(() =>
    api.GET("/api/v1/notifications", { params: { query: { page: 1, page_size: pageSize } } }),
  );
}

export function markNotificationRead(id: number): Promise<NotificationRead> {
  return call(() =>
    api.POST("/api/v1/notifications/{notification_id}/read", {
      params: { path: { notification_id: id } },
    }),
  );
}

export function markAllNotificationsRead(): Promise<UnreadCount> {
  return call(() => api.POST("/api/v1/notifications/read-all"));
}

export function getNotificationSettings(): Promise<NotificationSettings> {
  return call(() => api.GET("/api/v1/notifications/settings"));
}

export function updateNotificationSettings(body: NotificationSettings): Promise<NotificationSettings> {
  return call(() => api.PUT("/api/v1/notifications/settings", { body }));
}

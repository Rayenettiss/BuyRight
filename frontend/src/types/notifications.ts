import type { components } from "@/types/api";

/** GET /api/v1/notifications and friends (M7-03). */
export type NotificationRead = components["schemas"]["NotificationRead"];
export type NotificationPage = components["schemas"]["NotificationPage"];
export type NotificationSettings = components["schemas"]["NotificationSettings"];
export type NotificationType = NotificationRead["type"];
export type UnreadCount = components["schemas"]["UnreadCount"];

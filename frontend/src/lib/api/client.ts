import createClient from "openapi-fetch";
import { authMiddleware } from "@/lib/auth/middleware";
import type { paths } from "@/types/api";
import { API_URL } from "./config";

export const api = createClient<paths>({ baseUrl: API_URL });

api.use(authMiddleware);

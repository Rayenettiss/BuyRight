/** Base URL of the FastAPI backend, read from the environment (see .env.example). */
export const API_URL: string = (process.env.NEXT_PUBLIC_API_URL ?? "")
  .replace(/\/api\/v1\/?$/, "")
  .replace(/\/+$/, "");

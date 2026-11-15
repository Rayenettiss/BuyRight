# BuyRight frontend

Next.js 16 (App Router, TypeScript, Tailwind CSS v4), TanStack Query, react-hook-form + zod.
Before changing code, read `AGENTS.md`: this Next.js version differs from older ones.

## Getting started

```bash
npm ci
cp .env.example .env.local   # PowerShell: Copy-Item .env.example .env.local
npm run dev                  # http://localhost:3000
```

`NEXT_PUBLIC_API_URL` is the base URL of the FastAPI backend (default in `.env.example`:
`http://localhost:8000`). The backend must allow the frontend origin in its CORS settings.

## Typed API client

`src/types/api.d.ts` is generated from the backend OpenAPI schema and committed. After a
backend API change, start the backend and run:

```bash
npm run gen:api
```

`src/lib/api/client.ts` exposes the typed `openapi-fetch` client. Auth tokens live in
`src/lib/auth` (localStorage when "Remember me" is checked, sessionStorage otherwise).

## Design tokens

Colors, fonts, type scale, spacing, radius and elevation come from the Figma "Foundations"
frame and live in `src/app/globals.css` (Figma variable names as CSS variables, exposed to
Tailwind through `@theme`, for example `bg-primary`, `text-ink`, `rounded-md`, `font-display`,
`text-heading-1`). Fonts are self-hosted through `@fontsource` packages. Expected image files
are listed in `public/images/README.md`.

## Checks

```bash
npm run lint
npm run build
```

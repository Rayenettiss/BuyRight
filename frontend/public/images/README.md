# Images expected by the frontend

The files below are not in the repo yet. Until they exist, the UI shows an
`ImagePlaceholder` (a dashed box labelled with the expected file name). Drop each
file at the exact path below, then swap the usage as described at the end.

| File | Role | Suggested size | Used in |
| --- | --- | --- | --- |
| `logo.svg` | BuyRight check icon, shown next to the "BuyRight" wordmark | square, about 48 x 48 px (vector) | `src/components/ui/BrandLogo.tsx` (login and register, left card and Deep Blue panel) |
| `auth-illustration.png` | Shop and phone illustration on the dark panel | about 960 x 1200 px, transparent or Deep Blue background | `src/components/auth/AuthBrandPanel.tsx` (login and register, right panel, desktop only) |

## Swapping a placeholder for the real image

Replace the `ImagePlaceholder` line with `next/image`, one line each:

```tsx
// BrandLogo.tsx
<Image src="/images/logo.svg" alt="" width={48} height={48} className="shrink-0" />

// AuthBrandPanel.tsx
<Image src="/images/auth-illustration.png" alt="" width={480} height={600} className="h-auto w-full" />
```

Use `alt=""` for the logo (the wordmark next to it already names the brand) and
a short description for the illustration if it carries meaning. Remove the
unused `ImagePlaceholder` import afterwards.

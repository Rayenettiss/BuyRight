import { ImagePlaceholder } from "./ImagePlaceholder";

interface BrandLogoProps {
  /** "dark" for the white wordmark on the Deep Blue panel. */
  tone?: "light" | "dark";
}

export function BrandLogo({ tone = "light" }: BrandLogoProps) {
  const wordmarkColor = tone === "dark" ? "text-on-primary" : "text-ink";

  return (
    <div className="flex items-center gap-2">
      <ImagePlaceholder fileName="logo.svg" compact className="h-12 w-24 shrink-0" />
      <span className={`font-display text-heading-3 font-bold ${wordmarkColor}`}>
        BuyRight
      </span>
    </div>
  );
}

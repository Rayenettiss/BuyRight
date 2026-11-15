import { ImagePlaceholder } from "./ImagePlaceholder";
import Image from "next/image";
interface BrandLogoProps {
  /** "dark" for the white wordmark on the Deep Blue panel. */
  tone?: "light" | "dark";
}

export function BrandLogo({ tone = "light" }: BrandLogoProps) {
  const wordmarkColor = tone === "dark" ? "text-on-primary" : "text-ink";

  return (
    <div className="flex items-center gap-2">
      <Image src="/images/logo.png" alt="" width={48} height={48} className="shrink-0" />
      <span className={`font-display text-heading-3 font-bold ${wordmarkColor}`}>
        BuyRight
      </span>
    </div>
  );
}

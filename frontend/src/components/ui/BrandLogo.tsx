import Image from "next/image";

/** Logo mark (56px) and the "BuyRight" wordmark, as on the Figma auth screens. */
export function BrandLogo() {
  return (
    <div className="flex items-center gap-3 sm:gap-[clamp(0.75rem,2vw,1.875rem)]">
      <Image
        src="/images/logo.png"
        alt=""
        width={56}
        height={56}
        className="size-10 shrink-0 sm:size-14"
        priority
      />
      <span className="font-display text-auth-wordmark text-ink">BuyRight</span>
    </div>
  );
}

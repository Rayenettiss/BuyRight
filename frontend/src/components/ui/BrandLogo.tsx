import Image from "next/image";

/** Logo mark and the "BuyRight" wordmark, as on the Figma auth screens. */
export function BrandLogo() {
  return (
    <div className="flex items-center gap-(--auth-logo-gap)">
      <Image
        src="/images/logo.png"
        alt=""
        width={56}
        height={56}
        className="size-(--auth-logo) shrink-0"
        priority
      />
      <span className="font-display text-auth-wordmark text-ink">BuyRight</span>
    </div>
  );
}

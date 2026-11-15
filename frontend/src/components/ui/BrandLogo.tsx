import Image from "next/image";

/** Logo mark (56px) and the "BuyRight" wordmark, as on the Figma auth screens. */
export function BrandLogo() {
  return (
    <div className="flex items-center gap-[30px]">
      <Image
        src="/images/logo.png"
        alt=""
        width={56}
        height={56}
        className="size-14 shrink-0"
        priority
      />
      <span className="font-display text-heading-1 text-ink">BuyRight</span>
    </div>
  );
}

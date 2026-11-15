import Image from "next/image";

/**
 * Deep Blue panel of the login and register screens. Shown from lg (1024px).
 * It stretches to the height of the card; the illustration takes the leftover
 * height (object-contain), so it shrinks on short viewports instead of overflowing.
 */
export function AuthBrandPanel() {
  return (
    <aside className="m-[clamp(0.75rem,1.8vw,1.5625rem)] hidden min-w-0 flex-col items-center justify-center gap-[clamp(1rem,4dvh,4.9375rem)] rounded-[15px] bg-primary-hover p-[clamp(0.75rem,1.2vw,0.9375rem)] py-[clamp(1.5rem,4dvh,2rem)] lg:flex">
      <p className="font-display text-auth-title text-center text-on-primary">BuyRight</p>
      <p className="max-w-[620px] text-center font-display text-auth-tagline text-on-primary">
        <span className="block text-balance">Save with purpose. Spend with intention.</span>
        <span className="block text-balance">Money is a tool. Use it wisely.</span>
      </p>
      <div className="relative min-h-[clamp(9rem,28dvh,15rem)] w-full max-w-[480px] flex-1 basis-0 [max-height:404px]">
        <Image
          src="/images/auth-illustration.png"
          alt=""
          fill
          sizes="(min-width: 1024px) 480px, 0px"
          className="object-contain"
          priority
        />
      </div>
    </aside>
  );
}

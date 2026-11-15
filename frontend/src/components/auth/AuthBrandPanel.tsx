import Image from "next/image";

/**
 * Deep Blue panel of the login and register screens. Shown from lg (1024px).
 * It stretches to the height of the card; the illustration takes the leftover
 * height (object-contain), so it shrinks on short viewports instead of overflowing.
 */
export function AuthBrandPanel() {
  return (
    <aside className="m-(--auth-panel-m) hidden min-h-0 min-w-0 flex-col items-center justify-center gap-(--auth-panel-gap) rounded-(--auth-card-radius) bg-primary-hover p-(--auth-panel-pad) lg:flex">
      <p className="font-display text-auth-title text-center text-on-primary">BuyRight</p>
      <p className="text-center font-display text-auth-tagline text-on-primary">
        <span className="block text-balance">Save with purpose. Spend with intention.</span>
        <span className="block text-balance">Money is a tool. Use it wisely.</span>
      </p>
      <div className="auth-illustration relative min-h-0 w-full max-w-(--auth-illu-w) max-h-(--auth-illu-h) flex-1 basis-0">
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

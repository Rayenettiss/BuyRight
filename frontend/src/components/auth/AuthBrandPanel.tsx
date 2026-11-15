import Image from "next/image";

/** Deep Blue panel of the login and register screens (desktop only). */
export function AuthBrandPanel() {
  return (
    <aside className="m-[25px] hidden flex-col items-center justify-center gap-[79px] rounded-[15px] bg-primary-hover px-[15px] py-8 lg:flex">
      <p className="font-display text-display text-center text-on-primary">BuyRight</p>
      <p className="max-w-[620px] text-center font-display text-heading-2 text-on-primary">
        Save with purpose. Spend with intention.
        <br />
        Money is a tool. Use it wisely.
      </p>
      <Image
        src="/images/auth-illustration.png"
        alt=""
        width={480}
        height={404}
        className="h-auto w-full max-w-[480px]"
        priority
      />
    </aside>
  );
}

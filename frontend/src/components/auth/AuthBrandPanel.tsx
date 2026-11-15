import { BrandLogo } from "@/components/ui/BrandLogo";
import { ImagePlaceholder } from "@/components/ui/ImagePlaceholder";
import Image from "next/image";

export function AuthBrandPanel() {
  return (
    <aside className="hidden flex-col justify-between gap-8 bg-primary-hover p-12 md:flex">
      <div className="flex flex-col gap-4">
        <BrandLogo tone="dark" />
        <p className="max-w-xs font-display text-heading-2 text-on-primary">
          Save with purpose. Spend with intention. Money is a tool. Use it wisely.
        </p>
      </div>
      <Image src="/images/auth-illustration.png" alt="" width={480} height={600} className="h-auto w-full" loading="eager" />
    </aside>
  );
}

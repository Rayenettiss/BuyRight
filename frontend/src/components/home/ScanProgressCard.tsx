import Link from "next/link";

import { SECONDARY_LINK } from "@/components/app/PageContainer";
import { LiveIndicator, OverallProgress, ShopProgressList } from "@/components/scan/ScanProgress";
import type { StreamConnection } from "@/lib/scan/useJobStream";
import type { ScrapeJob } from "@/types/jobs";

/** Dashboard card while the latest scan is pending or running. */
export function ScanProgressCard({ job, connection }: { job: ScrapeJob; connection: StreamConnection }) {
  return (
    <section aria-labelledby="scan-progress" className="rounded-lg border border-line bg-surface p-6 shadow-card md:p-8">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h2 id="scan-progress" className="font-display text-heading-3 text-ink">
              Scanning your shops
            </h2>
            <LiveIndicator connection={connection} />
          </div>
          <p className="mt-1 text-small text-muted">
            You can leave this page, the scan keeps running. Your top picks appear here when it ends.
          </p>
        </div>
        <Link href="/scan" className={`${SECONDARY_LINK} h-10 px-4 text-small`}>
          Open scan
        </Link>
      </div>

      <div className="mt-6">
        <OverallProgress pct={job.progress_pct} />
      </div>

      {job.shop_tasks.length > 0 ? (
        <div className="mt-6">
          <ShopProgressList tasks={job.shop_tasks} />
        </div>
      ) : null}
    </section>
  );
}

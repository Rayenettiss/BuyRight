"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { PageContainer, PageHeader } from "@/components/app/PageContainer";
import { SetupStatus } from "@/components/home/SetupStatus";
import { CheckCircleIcon } from "@/components/ui/icons";
import { getJob, listJobs } from "@/lib/api/jobs";
import { getFinancialSummary, getSetup } from "@/lib/api/onboarding";
import { getProductVerdictCounts, getProducts, productQueryKeys, type ProductListParams } from "@/lib/api/products";
import { failedShopNames, isActiveStatus, JOBS_KEY, jobKey } from "@/lib/dashboard";
import { SETUP_KEY, SUMMARY_KEY } from "@/lib/onboarding/keys";
import { stepOf } from "@/lib/onboarding/screens";
import type { ScrapeJob } from "@/types/jobs";
import { Banner, InlineError, MessageCard } from "./Notice";
import { ScanProgressCard } from "./ScanProgressCard";
import { SummaryStrip } from "./SummaryStrip";
import { TopPicks, TopPicksSkeleton } from "./TopPicks";

const TOP_PICKS: ProductListParams = { page: 1, page_size: 6, sort: "verdict" };

function SetupLine({ complete, done, total, nextStep }: { complete: boolean; done: number; total: number; nextStep: number }) {
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-small text-muted">
      <CheckCircleIcon className={`size-5 ${complete ? "text-primary" : "text-muted"}`} />
      <span className="font-semibold text-ink-secondary">
        {complete ? "Setup done" : `Setup ${done} of ${total} done`}
      </span>
      <span aria-hidden="true">&middot;</span>
      <Link href={`/onboarding?step=${complete ? 1 : nextStep}`} className="font-semibold text-primary hover:underline">
        {complete ? "Edit setup" : "Finish setup"}
      </Link>
    </p>
  );
}

/** The scan finished (completed or partial): summary, top picks, notes. */
function Results({ job }: { job: ScrapeJob }) {
  const picks = useQuery({
    queryKey: productQueryKeys.list(TOP_PICKS),
    queryFn: () => getProducts(TOP_PICKS),
  });
  const counts = useQuery({ queryKey: productQueryKeys.counts, queryFn: getProductVerdictCounts });
  const hasBudget = picks.data?.has_budget ?? false;
  const summary = useQuery({ queryKey: SUMMARY_KEY, queryFn: getFinancialSummary, enabled: hasBudget });

  if (picks.isPending) {
    return (
      <>
        <div aria-hidden="true" className="h-24 animate-pulse rounded-lg bg-card" />
        <TopPicksSkeleton />
      </>
    );
  }
  if (picks.isError) {
    return (
      <InlineError message="We couldn't load your products." onRetry={() => void picks.refetch()} />
    );
  }

  const failed = failedShopNames(job);
  const total = picks.data.total;

  return (
    <>
      {job.status === "partial" && failed.length > 0 ? (
        <Banner action={{ label: "Edit my shops", href: "/onboarding?step=4" }}>
          Some shops could not be read: {failed.join(", ")}. Showing products from the other shops.
        </Banner>
      ) : null}

      {!hasBudget ? (
        <Banner action={{ label: "Set your budget", href: "/onboarding?step=3" }}>
          <strong className="font-semibold">Set your budget to see verdicts.</strong> We need it to tell what you can afford.
        </Banner>
      ) : null}

      {total === 0 ? (
        <MessageCard
          title="No products found"
          primary={{ label: "Edit my shops", href: "/onboarding?step=4" }}
          secondary={{ label: "Scan again", href: "/scan" }}
        >
          The scan did not find products in your shops and categories. Try other shops or categories.
        </MessageCard>
      ) : (
        <>
          <SummaryStrip
            available={summary.data?.available}
            counts={counts.data}
            total={total}
            hasBudget={hasBudget}
          />
          <TopPicks items={picks.data.items} hasBudget={hasBudget} />
        </>
      )}
    </>
  );
}

function DashboardBody() {
  const queryClient = useQueryClient();
  const pathname = usePathname();

  const jobs = useQuery({ queryKey: JOBS_KEY, queryFn: listJobs });
  const latest = jobs.data?.[0];

  // Poll the running job every 2 s until it ends.
  const detail = useQuery({
    queryKey: jobKey(latest?.id ?? 0),
    queryFn: () => getJob(latest!.id),
    enabled: latest !== undefined && isActiveStatus(latest.status),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status !== undefined && !isActiveStatus(status) ? false : 2000;
    },
  });
  const job = detail.data && detail.data.id === latest?.id ? detail.data : latest;
  const justEnded = job !== undefined && latest !== undefined && isActiveStatus(latest.status) && !isActiveStatus(job.status);

  // The scan ended: refresh the job list and the products.
  useEffect(() => {
    if (justEnded) {
      void queryClient.invalidateQueries({ queryKey: ["jobs", "list"] });
      void queryClient.invalidateQueries({ queryKey: ["products"] });
    }
  }, [justEnded, queryClient]);

  // Back on the dashboard (pages stay mounted): a scan may have started or ended on /scan.
  useEffect(() => {
    if (pathname === "/") {
      void queryClient.invalidateQueries({ queryKey: ["jobs", "list"] });
      void queryClient.invalidateQueries({ queryKey: ["products"] });
    }
  }, [pathname, queryClient]);

  if (jobs.isPending) {
    return (
      <div role="status" aria-busy="true" className="flex flex-col gap-6">
        <span className="sr-only">Loading your dashboard</span>
        <div className="h-24 animate-pulse rounded-lg bg-card" />
        <TopPicksSkeleton />
      </div>
    );
  }
  if (jobs.isError) {
    return <InlineError message="We couldn't load your scans." onRetry={() => void jobs.refetch()} />;
  }

  if (job === undefined) {
    return (
      <MessageCard title="Start your first scan" primary={{ label: "Start scan", href: "/scan" }}>
        BuyRight reads the shops you picked and tells you which products fit your budget.
      </MessageCard>
    );
  }

  if (isActiveStatus(job.status)) return <ScanProgressCard job={job} />;

  if (job.status === "failed") {
    return (
      <MessageCard
        title="The scan failed"
        primary={{ label: "Try again", href: "/scan" }}
        secondary={{ label: "Edit my shops", href: "/onboarding?step=4" }}
      >
        None of your shops could be read. Check your shops, or try again in a moment.
      </MessageCard>
    );
  }

  return <Results job={job} />;
}

/**
 * Discover home. Before the user can scan (profile and shopping preferences
 * missing), only the setup card shows. After that: scan state, summary and top picks.
 */
export function Dashboard() {
  const setup = useQuery({ queryKey: SETUP_KEY, queryFn: getSetup });

  if (setup.isPending || setup.isError || !setup.data.readiness.can_scan) return <SetupStatus />;

  return (
    <PageContainer>
      <PageHeader title="Discover" description="Products from your shops, ranked by how well they fit your budget." />
      <SetupLine
        complete={setup.data.is_complete}
        done={setup.data.completed}
        total={setup.data.total}
        nextStep={stepOf(setup.data.next_section ?? "profile")}
      />
      <DashboardBody />
    </PageContainer>
  );
}

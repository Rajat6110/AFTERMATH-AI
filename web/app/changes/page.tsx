"use client";

import { GitCompareArrows } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { AnalysisList } from "@/components/changes/AnalysisList";
import { ChangeComposer } from "@/components/changes/ChangeComposer";
import { Button, EmptyState, PageHeader } from "@/components/ui/primitives";
import { useAnalyses, useRepos } from "@/lib/hooks";

export default function ChangesPage() {
  return (
    <Suspense fallback={<div className="h-40 animate-pulse rounded-xl bg-panel" />}>
      <Changes />
    </Suspense>
  );
}

function Changes() {
  const params = useSearchParams();
  const repos = useRepos();
  const analyses = useAnalyses(undefined, 50);
  const ready = (repos.data ?? []).filter((r) => r.latest_revision);

  return (
    <>
      <PageHeader
        section="Impact"
        title="Change analysis"
        icon={<GitCompareArrows size={26} />}
        description="What a commit, branch or pull request changes, and every file that depends on it. Each affected file shows the chain of imports and calls that reaches it."
      />
      {repos.isLoading ? (
        <div className="h-60 animate-pulse rounded-xl bg-panel" />
      ) : ready.length === 0 ? (
        <EmptyState
          title="No scanned repositories yet"
          action={
            <Link href="/">
              <Button variant="primary">Connect a repository</Button>
            </Link>
          }
        >
          Change analysis compares a diff with a repository&apos;s dependency graph. Connect a repository and let its first scan finish.
        </EmptyState>
      ) : (
        <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
          <ChangeComposer repos={ready} initialRepo={Number(params.get("repo")) || undefined} />
          <section className="rounded-xl border border-line bg-panel" aria-label="Recent analyses">
            <header className="flex items-baseline justify-between border-b border-line px-5 py-4">
              <h2 className="text-[15px] font-semibold text-ink">Recent analyses</h2>
              <span className="text-[12px] text-faint">{analyses.data?.length ?? 0} kept</span>
            </header>
            {analyses.data?.length ? (
              <AnalysisList items={analyses.data} />
            ) : (
              <p className="px-5 py-6 text-[13px] leading-relaxed text-muted">
                Nothing analysed yet. Pick a recent commit on the left; the result opens on its own page and stays listed here.
              </p>
            )}
          </section>
        </div>
      )}
    </>
  );
}

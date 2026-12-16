"use client";

import { LayoutGrid, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { AnalysisList } from "@/components/changes/AnalysisList";
import { ConnectDialog } from "@/components/repos/ConnectDialog";
import { Hotspots } from "@/components/repos/Hotspots";
import { RepoCard } from "@/components/repos/RepoCard";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import { Button, EmptyState, PageHeader } from "@/components/ui/primitives";
import { compact } from "@/lib/format";
import { useAnalyses, useOverview, useRepos } from "@/lib/hooks";
import type { Repo } from "@/lib/types";

type Sort = "recent" | "name" | "size";

const SORTS: Record<Sort, (a: Repo, b: Repo) => number> = {
  recent: (a, b) => (b.last_scanned_at ?? b.created_at).localeCompare(a.last_scanned_at ?? a.created_at),
  name: (a, b) => a.full_name.localeCompare(b.full_name),
  size: (a, b) => (b.stats.loc ?? 0) - (a.stats.loc ?? 0),
};

/** A number in the summary sentence: bright, counting up the first time it appears. */
function Num({ value, fmt = String }: { value: number; fmt?: (n: number) => string }) {
  return (
    <span className="font-display font-semibold text-ink">
      <AnimatedNumber value={value} format={(n) => fmt(Math.round(n))} />
    </span>
  );
}

export default function OverviewPage() {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>("recent");
  const repos = useRepos();
  const overview = useOverview();
  const analyses = useAnalyses(undefined, 4);

  const list = useMemo(
    () =>
      (repos.data ?? [])
        .filter((r) => r.full_name.toLowerCase().includes(q.toLowerCase()))
        .sort(SORTS[sort]),
    [repos.data, q, sort],
  );
  const o = overview.data;
  const scanned = useMemo(
    () => (repos.data ?? []).filter((r) => r.latest_revision).sort(SORTS.recent),
    [repos.data],
  );
  const [hotRepo, setHotRepo] = useState<number | null>(null);
  const hotId = hotRepo ?? scanned[0]?.id ?? 0;

  return (
    <>
      <PageHeader
        section="Workspace"
        icon={<LayoutGrid size={26} />}
        title="Repositories overview"
        description="Every connected repository, how much of it Aftermath has indexed, and what was left out. Open one to browse its files."
        actions={
          <Button variant="primary" onClick={() => setOpen(true)}>
            <Plus size={16} /> Connect repository
          </Button>
        }
      />

      {o && o.repositories > 0 && (
        <p className="mb-9 max-w-[52ch] text-[22px] leading-[1.45] text-muted sm:text-[26px]" data-testid="overview-summary">
          Watching{" "}
          <Num value={o.ready} /> {o.ready === 1 ? "repository" : "repositories"}
          {o.ready < o.repositories && <> (of {o.repositories})</>}: <Num value={o.files_indexed} fmt={compact} /> files and{" "}
          <Num value={o.loc} fmt={compact} /> lines in <Num value={o.languages} />{" "}
          {o.languages === 1 ? "language" : "languages"}.
          {o.active_runs > 0 && (
            <>
              {" "}
              <Num value={o.active_runs} /> {o.active_runs === 1 ? "scan is" : "scans are"} running.
            </>
          )}
        </p>
      )}

      {hotId > 0 && (
        <div className="mb-6">
          <Hotspots
            repoId={hotId}
            action={
              scanned.length > 1 ? (
                <select
                  value={hotId}
                  onChange={(e) => setHotRepo(Number(e.target.value))}
                  aria-label="Repository for hotspots"
                  className="h-8 rounded-[10px] border border-line-strong bg-panel-2 px-2 text-[13px] text-ink"
                >
                  {scanned.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.full_name}
                    </option>
                  ))}
                </select>
              ) : (
                <span className="font-mono text-[12.5px] text-muted">{scanned[0]?.full_name}</span>
              )
            }
          />
        </div>
      )}

      {(analyses.data?.length ?? 0) > 0 && (
        <section className="mb-6 rounded-xl border border-line bg-panel" aria-label="Recent change analyses">
          <header className="flex items-baseline justify-between border-b border-line px-4 py-3">
            <h2 className="text-[14px] font-semibold text-ink">Recent change analyses</h2>
            <Link href="/changes" className="text-[12.5px] text-accent hover:underline">
              Analyse a change
            </Link>
          </header>
          <AnalysisList items={analyses.data!.slice(0, 4)} />
        </section>
      )}

      {repos.isError ? (
        <EmptyState title="Can't reach the Aftermath API">
          The dashboard could not load repositories. Check that the API is running on port 8000
          (<span className="font-mono">uvicorn aftermath.api.main:app</span>) and refresh.
        </EmptyState>
      ) : repos.data && repos.data.length === 0 ? (
        <EmptyState
          title="No repositories yet"
          action={
            <Button variant="primary" onClick={() => setOpen(true)}>
              <Plus size={16} /> Connect repository
            </Button>
          }
        >
          Connect a GitHub repository to see its structure. Aftermath copies it read-only, detects
          languages, and skips secrets, vendored code and generated files.
        </EmptyState>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <label className="relative flex-1 sm:max-w-sm">
              <Search size={15} className="absolute top-1/2 left-3 -translate-y-1/2 text-faint" />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Filter repositories"
                aria-label="Filter repositories"
                className="h-9 w-full rounded-lg border border-line bg-panel pr-3 pl-9 text-sm text-ink placeholder:text-faint focus:border-accent focus:outline-none"
              />
            </label>
            <label className="ml-auto flex items-center gap-2 text-[13px] text-muted">
              Sort
              <select
                value={sort}
                onChange={(e) => setSort(e.target.value as Sort)}
                className="h-9 rounded-lg border border-line bg-panel px-2 text-sm text-ink focus:border-accent focus:outline-none"
              >
                <option value="recent">Last scanned</option>
                <option value="name">Name</option>
                <option value="size">Size</option>
              </select>
            </label>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {list.map((r) => (
              <RepoCard key={r.id} repo={r} />
            ))}
            {!repos.data &&
              Array.from({ length: 3 }).map((_, i) => (
                <div key={i} className="h-64 animate-pulse rounded-xl border border-line bg-panel" />
              ))}
          </div>
        </>
      )}
      <ConnectDialog open={open} onClose={() => setOpen(false)} />
    </>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import type { ReactNode } from "react";
import { api } from "@/lib/api";

type HotspotData = {
  weeks: number;
  end: number | null;
  files: { path: string; commits: number; importers: number; score: number; weekly: number[] }[];
  risk: { week: number; analyses: number; high: number; avg_score: number | null }[];
};

/** Weekly commit counts as a small line; the last point is the week of the latest commit. */
function Sparkline({ values, label }: { values: number[]; label: string }) {
  const w = 96;
  const h = 22;
  const max = Math.max(1, ...values);
  const step = values.length > 1 ? w / (values.length - 1) : w;
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(h - 2 - (v / max) * (h - 4)).toFixed(1)}`);
  const last = pts[pts.length - 1]?.split(",");
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label} className="shrink-0 overflow-visible">
      <polyline points={pts.join(" ")} fill="none" stroke="var(--color-blast)" strokeWidth={1.5} strokeLinejoin="round" />
      {last && <circle cx={last[0]} cy={last[1]} r={2} fill="var(--color-blast)" />}
    </svg>
  );
}

/**
 * Files that change often and that much of the code depends on: weekly churn over the fetched
 * history, ranked by commits × √(1 + importers). Below, the risk of analysed changes per week.
 */
export function Hotspots({ repoId, title, action }: { repoId: number; title?: ReactNode; action?: ReactNode }) {
  const q = useQuery({
    queryKey: ["hotspots", repoId],
    queryFn: () => api.get<HotspotData>(`/api/repos/${repoId}/hotspots?weeks=12&limit=6`),
    enabled: repoId > 0,
    staleTime: 60_000,
  });
  const d = q.data;
  const analysed = d?.risk.reduce((n, r) => n + r.analyses, 0) ?? 0;
  const riskMax = Math.max(1, ...(d?.risk.map((r) => r.analyses) ?? [1]));

  return (
    <section className="rounded-xl border border-line bg-panel" data-testid="hotspots">
      <header className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-4 py-3">
        <h2 className="text-[14px] font-semibold text-ink">{title ?? "Hotspots"}</h2>
        {action}
      </header>
      {q.isLoading ? (
        <div className="m-4 h-32 animate-pulse rounded-lg bg-panel-2" />
      ) : q.isError || !d ? (
        <p className="px-4 py-3 text-[13px] text-seed">Could not load hotspots.</p>
      ) : d.files.length === 0 ? (
        <p className="px-4 py-3 text-[13px] text-muted">
          No analysable file changed in the last {d.weeks} weeks of fetched history.
        </p>
      ) : (
        <>
          <p className="px-4 pt-3 text-[12.5px] leading-relaxed text-muted">
            Files that change often and that other files depend on. Lines show commits per week over the {d.weeks}{" "}
            weeks up to the latest commit
            {d.end ? ` (${new Date(d.end * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" })})` : ""}.
          </p>
          <ul className="px-2 py-2">
            {d.files.map((f) => (
              <li key={f.path}>
                <Link
                  href={`/explorer?repo=${repoId}&node=${encodeURIComponent(f.path)}`}
                  className="flex items-center gap-3 rounded-md px-2 py-1.5 hover:bg-panel-2"
                  title={`${f.path}: ${f.commits} commits, imported by ${f.importers} files`}
                >
                  <span className="min-w-0 flex-1 truncate text-left font-mono text-[12.5px] text-ink [direction:rtl]">
                    <bdi>{f.path}</bdi>
                  </span>
                  <Sparkline values={f.weekly} label={`${f.commits} commits over ${d.weeks} weeks`} />
                  <span className="w-24 text-right font-mono text-[12px] whitespace-nowrap text-muted tabular-nums">
                    {f.commits} commit{f.commits === 1 ? "" : "s"}
                  </span>
                  <span className="hidden w-24 text-right text-[12px] text-faint sm:inline">
                    {f.importers} importer{f.importers === 1 ? "" : "s"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          {analysed > 0 && (
            <div className="border-t border-line px-4 py-3">
              <p className="text-[12.5px] text-muted">
                Change analyses per week, high risk in red ({analysed} in the last {d.weeks} weeks)
              </p>
              <div className="mt-2 flex h-10 items-end gap-1" role="img" aria-label="Change analyses per week">
                {d.risk.map((r) => (
                  <div
                    key={r.week}
                    className="flex flex-1 flex-col justify-end overflow-hidden rounded-sm bg-line/50"
                    style={{ height: "100%" }}
                    title={
                      r.analyses
                        ? `${r.analyses} analys${r.analyses === 1 ? "is" : "es"}, ${r.high} high risk, average risk ${r.avg_score}`
                        : "No analyses"
                    }
                  >
                    <div style={{ height: `${(r.analyses / riskMax) * 100}%` }} className="flex flex-col justify-end bg-accent/60">
                      <div style={{ height: r.analyses ? `${(r.high / r.analyses) * 100}%` : 0 }} className="bg-seed" />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}

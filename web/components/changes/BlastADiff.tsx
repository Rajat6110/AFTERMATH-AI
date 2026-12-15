"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Zap } from "lucide-react";
import Link from "next/link";
import { Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAnalyses } from "@/lib/hooks";
import type { AnalysisBrief, Commit } from "@/lib/types";
import { analysisTitle, RiskChip } from "./meta";

/** The explorer's "Blast a diff" card: one click on a recent commit overlays its cone. */
export function BlastADiff({ repoId, onOverlay }: { repoId: number; onOverlay: (analysisId: number) => void }) {
  const qc = useQueryClient();
  const commits = useQuery({
    queryKey: ["commits", repoId, 4],
    queryFn: () => api.get<Commit[]>(`/api/repos/${repoId}/commits?limit=4`),
  });
  const recent = useAnalyses(repoId);
  const run = useMutation({
    mutationFn: (sha: string) => api.post<AnalysisBrief>(`/api/repos/${repoId}/analyses`, { kind: "commit", commit: sha }),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ["analyses"] });
      onOverlay(a.id);
    },
  });
  const done = (recent.data ?? []).filter((a) => a.status === "done").slice(0, 3);

  return (
    <div className="rounded-xl border border-line p-4" data-testid="blast-a-diff">
      <p className="flex items-center gap-2 text-[13px] font-semibold uppercase tracking-[0.08em] text-ink">
        <Zap size={14} className="text-blast" /> Blast a diff
      </p>
      <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted">Pick a commit to light up every file it can reach.</p>
      <ul className="mt-3 space-y-1">
        {commits.data
          ?.filter((c) => c.parents.length > 0)
          .slice(0, 3)
          .map((c) => (
            <li key={c.sha}>
              <button
                onClick={() => run.mutate(c.sha)}
                disabled={run.isPending}
                className="flex w-full items-baseline gap-2 rounded-md px-1.5 py-1.5 text-left hover:bg-panel-2 disabled:opacity-50"
                title={`Analyse ${c.sha.slice(0, 7)}`}
              >
                <span className="font-mono text-[11.5px] text-blast">{c.sha.slice(0, 7)}</span>
                <span className="min-w-0 flex-1 truncate text-[12.5px] text-ink">{c.subject}</span>
                {run.isPending && run.variables === c.sha && <Spinner className="text-blast" />}
              </button>
            </li>
          ))}
      </ul>
      {run.isError && <p className="mt-2 text-[12px] text-seed">{(run.error as Error).message}</p>}
      {done.length > 0 && (
        <>
          <p className="mt-3 text-[11.5px] text-faint">Earlier analyses</p>
          <ul className="mt-1 space-y-1">
            {done.map((a) => (
              <li key={a.id}>
                <button onClick={() => onOverlay(a.id)} className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-panel-2">
                  <span className="min-w-0 flex-1 truncate text-[12.5px] text-muted">{analysisTitle(a)}</span>
                  <RiskChip level={a.risk_level} />
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      <Link href={`/changes?repo=${repoId}`} className="mt-3 block text-[12.5px] text-accent hover:underline">
        Compare branches or paste a diff
      </Link>
    </div>
  );
}

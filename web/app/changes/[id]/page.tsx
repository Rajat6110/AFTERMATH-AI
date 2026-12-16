"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AlertTriangle, ArrowLeft, Trash2, Waypoints } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { BlastPanel } from "@/components/changes/BlastPanel";
import { ChangedSymbols } from "@/components/changes/ChangedSymbols";
import { DiffView } from "@/components/changes/DiffView";
import { analysisKindLabel, analysisTitle, Delta, refLine, RiskChip } from "@/components/changes/meta";
import { InvestigateButton } from "@/components/investigations/InvestigateButton";
import { FilePreview } from "@/components/repos/FilePreview";
import { Button, EmptyState, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useAnalysis } from "@/lib/hooks";
import { AnimatePresence } from "motion/react";
import { Drawer } from "@/components/ui/Overlay";

const STAGES = [
  ["queued", "Waiting for a worker"],
  ["diff", "Reading the diff"],
  ["symbols", "Finding changed functions and classes"],
  ["cone", "Walking the dependency graph"],
  ["risk", "Scoring risk and picking tests"],
] as const;

export default function AnalysisPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const q = useAnalysis(Number(id));
  const a = q.data;
  const [file, setFile] = useState<string | null>(null);
  const [focusLine, setFocusLine] = useState<number | null>(null);
  const [code, setCode] = useState<{ path: string; line?: number | null } | null>(null);
  const openCode = useCallback((path: string, line?: number | null) => setCode({ path, line }), []);

  const remove = useMutation({
    mutationFn: () => api.del(`/api/analyses/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["analyses"] });
      router.push("/changes");
    },
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setCode(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (q.isLoading) return <div className="h-40 animate-pulse rounded-xl bg-panel" />;
  if (q.isError || !a)
    return (
      <EmptyState
        title="Analysis not found"
        action={
          <Link href="/changes">
            <Button>Back to change analysis</Button>
          </Link>
        }
      >
        It may have been deleted.
      </EmptyState>
    );

  const active = a.status === "queued" || a.status === "running";
  const s = a.summary ?? {};
  const stageIndex = STAGES.findIndex(([k]) => k === a.stage);

  return (
    <>
      <div className="mb-6">
        <Link href="/changes" className="inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-ink">
          <ArrowLeft size={14} /> Change analysis
        </Link>
        <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 max-w-3xl">
            <h1
              className="line-clamp-2 text-[22px] leading-tight font-semibold tracking-tight text-ink sm:text-[26px]"
              title={analysisTitle(a)}
              data-testid="analysis-title"
            >
              {analysisTitle(a)}
            </h1>
            <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
              {a.status === "done" && <RiskChip level={a.risk_level} score={a.risk_score} />}
              <span>{analysisKindLabel(a)}</span>
              <span className="font-mono text-ink">{refLine(a)}</span>
              {a.repository_name && <span>{a.repository_name}</span>}
              <span>
                {a.files_changed} {a.files_changed === 1 ? "file" : "files"} <Delta add={a.additions} del={a.deletions} />
              </span>
              <span className="text-faint">
                {timeAgo(a.created_at)}
                {a.duration_ms != null && ` · ${(a.duration_ms / 1000).toFixed(1)} s`}
              </span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            {a.status === "done" && <InvestigateButton analysisId={a.id} />}
            {a.status === "done" && (
              <Link href={`/explorer?repo=${a.repository_id}&analysis=${a.id}`}>
                <Button variant="primary">
                  <Waypoints size={15} /> Show on graph
                </Button>
              </Link>
            )}
            {!active && (
              <Button variant="ghost" onClick={() => remove.mutate()} disabled={remove.isPending} aria-label="Delete this analysis" title="Delete this analysis">
                <Trash2 size={15} />
              </Button>
            )}
          </div>
        </div>
      </div>

      {active ? (
        <section className="max-w-xl rounded-xl border border-accent/30 bg-panel p-5" aria-live="polite">
          <ol className="space-y-2.5">
            {STAGES.map(([key, label], i) => (
              <li key={key} className={clsx("flex items-center gap-3 text-[13px]", i < stageIndex ? "text-muted" : i === stageIndex ? "text-ink" : "text-faint")}>
                {i === stageIndex ? <Spinner className="text-accent" /> : <span className={clsx("h-1.5 w-1.5 rounded-full", i < stageIndex ? "bg-accent" : "bg-line-strong")} />}
                {label}
              </li>
            ))}
          </ol>
        </section>
      ) : a.status === "failed" ? (
        <EmptyState
          title="The analysis failed"
          action={
            <Link href={`/changes?repo=${a.repository_id}`}>
              <Button>Try another change</Button>
            </Link>
          }
        >
          <span className="text-seed">{a.error}</span>
        </EmptyState>
      ) : (
        <>
          {(s.warnings?.length ?? 0) > 0 && (
            <div className="mb-4 space-y-1 rounded-lg border border-warn/30 bg-warn/5 px-4 py-3" role="note">
              {s.warnings!.map((w) => (
                <p key={w} className="flex gap-2 text-[13px] text-warn">
                  <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {w}
                </p>
              ))}
            </div>
          )}
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_400px]">
            <div className="min-w-0 space-y-5">
              <ChangedSymbols
                symbols={a.changed_symbols}
                onJump={(path, line) => {
                  setFile(path);
                  setFocusLine(line);
                }}
              />
              <DiffView
                a={a}
                selected={file}
                onSelect={(p) => {
                  setFile(p);
                  setFocusLine(null);
                }}
                focusLine={focusLine}
              />
            </div>
            <BlastPanel a={a} onOpenCode={openCode} />
          </div>
        </>
      )}

      <AnimatePresence>
        {code && (
          <Drawer key="code" onClose={() => setCode(null)} label={`Source of ${code.path}`}>
            <FilePreview
              repoId={a.repository_id}
              file={{ path: code.path, language: "Python", size: 0, loc: 0, excluded_reason: null, parse_status: "ok" }}
              highlightLine={code.line}
              onClose={() => setCode(null)}
              fill
            />
          </Drawer>
        )}
      </AnimatePresence>
    </>
  );
}

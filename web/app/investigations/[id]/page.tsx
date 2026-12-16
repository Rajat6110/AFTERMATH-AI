"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowLeft, ChevronDown, ChevronRight, Download, RotateCw, ShieldCheck, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { analysisTitle, RiskChip } from "@/components/changes/meta";
import { ReviewDrafts } from "@/components/github/ReviewDrafts";
import { AgentTimeline } from "@/components/investigations/AgentTimeline";
import { FindingCard } from "@/components/investigations/FindingCard";
import { GeneratedTestCard } from "@/components/investigations/GeneratedTestCard";
import { AGENT_LABEL, money, seconds, tokens } from "@/components/investigations/meta";
import { AnimatePresence } from "motion/react";
import { SourceDrawer, type SourceTarget } from "@/components/investigations/SourceDrawer";
import { Button, EmptyState, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useAnalysis, useInvestigation } from "@/lib/hooks";
import type { AgentName, InvestigationBrief, InvestigationDetail } from "@/lib/types";

function ScoreCard({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: string }) {
  return (
    <div className="rounded-xl border border-line bg-panel px-4 py-3">
      <p className="text-[12px] text-muted">{label}</p>
      <p className={clsx("mt-1 text-[22px] leading-none font-semibold capitalize", tone ?? "text-ink")}>{value}</p>
      {hint && <p className="mt-1.5 text-[11.5px] leading-snug text-faint">{hint}</p>}
    </div>
  );
}

function ExportMenu({ id }: { id: number }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  return (
    <div className="relative" ref={ref}>
      <Button onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="menu">
        <Download size={15} /> Export <ChevronDown size={14} />
      </Button>
      {open && (
        <div role="menu" className="absolute right-0 z-20 mt-1 w-44 overflow-hidden rounded-lg border border-line-strong bg-panel shadow-2xl shadow-black/50">
          <a role="menuitem" href={`/api/investigations/${id}/export?format=md`} className="block px-3 py-2 text-[13px] text-ink hover:bg-panel-2">
            Markdown
          </a>
          <a role="menuitem" href={`/api/investigations/${id}/export?format=json`} className="block px-3 py-2 text-[13px] text-ink hover:bg-panel-2">
            JSON
          </a>
          <button
            role="menuitem"
            onClick={() => {
              setOpen(false);
              setTimeout(() => window.print(), 50);
            }}
            className="block w-full px-3 py-2 text-left text-[13px] text-ink hover:bg-panel-2"
          >
            PDF (print)
          </button>
        </div>
      )}
    </div>
  );
}

function Report({ inv, onOpen }: { inv: InvestigationDetail; onOpen: (t: SourceTarget) => void }) {
  const r = inv.report;
  const analysis = useAnalysis(inv.analysis_id).data;
  const [showRejected, setShowRejected] = useState(false);
  const s = inv.analysis?.summary ?? {};
  const factor = (key: string) => analysis?.risk_factors.find((f) => f.key === key);
  const breaking = (factor("interface")?.points ?? 0) > 0;
  const rejected = r.rejected_claims ?? [];
  const conf = { high: "text-ok", medium: "text-warn", low: "text-seed" }[r.confidence ?? "medium"];

  return (
    <div className="min-w-0 space-y-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="score-cards">
        <ScoreCard label="Reach" value={String(s.affected_files ?? 0)} hint={`${s.direct ?? 0} direct · ${s.transitive ?? 0} further away`} />
        <ScoreCard
          label="Interface"
          value={breaking ? "Breaking" : "Compatible"}
          tone={breaking ? "text-seed" : "text-ok"}
          hint={factor("interface")?.detail}
        />
        <ScoreCard label="Test coverage" value={String(factor("coverage")?.value ?? "—")} hint={factor("coverage")?.detail} />
        <ScoreCard label="Confidence" value={r.confidence ?? "—"} tone={conf} hint={r.confidence_reason} />
      </div>

      {inv.analysis?.risk_score != null && (
        <div className="rounded-xl border border-line bg-panel px-5 py-4">
          <div className="flex items-baseline justify-between">
            <span className="text-[13px] text-muted">Risk from the rules engine</span>
            <RiskChip level={inv.analysis.risk_level} score={inv.analysis.risk_score} />
          </div>
          <div className="mt-2 h-1.5 rounded-full bg-line">
            <div
              className={clsx("h-full rounded-full", { high: "bg-seed", medium: "bg-warn", low: "bg-ok" }[inv.analysis.risk_level ?? "low"])}
              style={{ width: `${Math.max(2, inv.analysis.risk_score)}%` }}
            />
          </div>
        </div>
      )}

      <section className="rounded-xl border border-line bg-panel p-5" aria-label="What we found">
        {r.headline && (
          <p className="max-w-[70ch] text-[18px] leading-snug font-medium text-ink" data-testid="report-headline">
            {r.headline}
          </p>
        )}
        {(r.summary_points?.length ?? 0) > 0 && (
          <ul className="mt-3 max-w-[75ch] space-y-1.5">
            {r.summary_points!.map((p) => (
              <li key={p} className="flex gap-2.5 text-[14px] leading-relaxed text-muted">
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
                {p}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-xl border border-line bg-panel px-5 pt-4 pb-1" aria-label="Findings">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[15px] font-semibold text-ink">Findings</h2>
          <span className="text-[12px] text-faint">Mark each one right or wrong: it measures how often the agents are mistaken.</span>
        </div>
        {inv.findings.length === 0 ? (
          <p className="py-4 text-[13.5px] text-muted">
            {r.early_exit
              ? "The change does not touch code other code uses."
              : rejected.length
                ? "No finding survived the evidence checks; the removed claims are listed below."
                : "The agents read the changed code and its callers and found nothing this change is likely to break."}
          </p>
        ) : (
          <ul>
            {inv.findings.map((f) => (
              <FindingCard key={f.id} f={f} investigationId={inv.id} onOpen={onOpen} />
            ))}
          </ul>
        )}
      </section>

      {inv.tests.length > 0 && (
        <section aria-label="Generated tests">
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-[15px] font-semibold text-ink">Generated tests</h2>
            <span className="flex items-center gap-1.5 text-[12px] text-faint">
              <ShieldCheck size={13} /> Nothing runs until you approve it
            </span>
          </div>
          <div className="space-y-3">
            {inv.tests.map((t) => (
              <GeneratedTestCard key={t.id} t={t} />
            ))}
          </div>
        </section>
      )}

      {inv.analysis?.kind === "pr" && inv.analysis.pr_number && inv.findings.length > 0 && (
        <ReviewDrafts investigationId={inv.id} prNumber={inv.analysis.pr_number} />
      )}

      {(r.open_questions?.length ?? 0) > 0 && (
        <section className="rounded-xl border border-line bg-panel p-5" aria-label="Open questions">
          <h2 className="text-[15px] font-semibold text-ink">Open questions</h2>
          <ul className="mt-2 max-w-[75ch] space-y-1.5">
            {r.open_questions!.map((q) => (
              <li key={q} className="text-[13.5px] leading-relaxed text-muted">
                {q}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="rounded-xl border border-dashed border-line-strong px-5 py-4" aria-label="Evidence checks">
        <p className="text-[13px] text-muted" data-testid="evidence-summary">
          Every finding cites code that Aftermath checked line by line.{" "}
          <span className="text-ink">
            {r.evidence?.verified ?? 0} of {r.evidence?.refs ?? 0}
          </span>{" "}
          cited references matched the code; <span className="text-ink">{rejected.length}</span> claim{rejected.length === 1 ? " was" : "s were"}{" "}
          removed for evidence that did not.
        </p>
        {rejected.length > 0 && (
          <>
            <button
              onClick={() => setShowRejected(!showRejected)}
              aria-expanded={showRejected}
              className="mt-2 flex items-center gap-1 text-[12.5px] text-accent hover:underline print:hidden"
            >
              <ChevronRight size={13} className={clsx("transition-transform", showRejected && "rotate-90")} />
              {showRejected ? "Hide removed claims" : "Show removed claims"}
            </button>
            {showRejected && (
              <ul className="mt-2 space-y-2">
                {rejected.map((c, i) => (
                  <li key={i} className="text-[12.5px]">
                    <span className="text-ink line-through decoration-faint">{c.title}</span>
                    <span className="block font-mono text-[11.5px] text-faint">{c.reason}</span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>
    </div>
  );
}

export default function InvestigationPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const q = useInvestigation(Number(id));
  const inv = q.data;
  const [source, setSource] = useState<SourceTarget | null>(null);

  const rerun = useMutation({
    mutationFn: () => api.post<InvestigationBrief>(`/api/analyses/${inv!.analysis_id}/investigations`),
    onSuccess: (n) => {
      qc.invalidateQueries({ queryKey: ["investigations"] });
      router.push(`/investigations/${n.id}`);
    },
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/investigations/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["investigations"] });
      router.push("/investigations");
    },
  });

  if (q.isLoading) return <div className="h-40 animate-pulse rounded-xl bg-panel" />;
  if (!inv)
    return (
      <EmptyState
        title="Investigation not found"
        action={
          <Link href="/investigations">
            <Button>All investigations</Button>
          </Link>
        }
      >
        It may have been deleted.
      </EmptyState>
    );

  const active = inv.status === "queued" || inv.status === "running";
  const totalIn = inv.input_tokens + inv.cache_read_tokens + inv.cache_write_tokens;

  return (
    <>
      <div className="mb-6">
        <Link href="/investigations" className="inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-ink print:hidden">
          <ArrowLeft size={14} /> Investigations
        </Link>
        <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 max-w-3xl">
            <p className="text-[13px] text-muted">Investigation {inv.id}</p>
            <h1
              className="mt-1 line-clamp-2 text-[22px] leading-tight font-semibold tracking-tight text-ink sm:text-[26px]"
              title={inv.analysis ? analysisTitle(inv.analysis) : (inv.analysis_title ?? undefined)}
            >
              {inv.analysis ? analysisTitle(inv.analysis) : inv.analysis_title}
            </h1>
            <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-muted">
              <span>{inv.repository_name}</span>
              <Link href={`/changes/${inv.analysis_id}`} className="text-accent hover:underline print:hidden">
                Change analysis
              </Link>
              <span className="font-mono">
                {inv.provider} · {inv.model}
              </span>
              <span title={`${totalIn.toLocaleString()} input tokens (${inv.cache_read_tokens.toLocaleString()} from cache), ${inv.output_tokens.toLocaleString()} output`}>
                {tokens(totalIn)} in · {tokens(inv.output_tokens)} out ·{" "}
                {inv.report?.cost_known === false ? "cost not reported by the provider" : `about ${money(inv.cost_usd)}`}
              </span>
              <span className="text-faint">
                {timeAgo(inv.created_at)}
                {inv.duration_ms != null && ` · ${seconds(inv.duration_ms)}`}
              </span>
            </p>
          </div>
          <div className="flex items-center gap-2 print:hidden">
            {inv.status === "done" && <ExportMenu id={inv.id} />}
            {!active && (
              <Button onClick={() => rerun.mutate()} disabled={rerun.isPending}>
                <RotateCw size={15} /> Re-run
              </Button>
            )}
            {!active && (
              <Button variant="ghost" onClick={() => remove.mutate()} aria-label="Delete this investigation" title="Delete this investigation">
                <Trash2 size={15} />
              </Button>
            )}
          </div>
        </div>
        {(rerun.isError || remove.isError) && (
          <p className="mt-2 text-[13px] text-seed">{((rerun.error || remove.error) as Error).message}</p>
        )}
      </div>

      <div className="grid items-start gap-5 lg:grid-cols-[300px_minmax(0,1fr)] print:block">
        <div className="space-y-4 lg:sticky lg:top-4">
          <AgentTimeline investigationId={inv.id} status={inv.status} />
        </div>
        {active ? (
          <section className="rounded-xl border border-accent/30 bg-panel p-6" aria-live="polite">
            <p className="flex items-center gap-2.5 text-[15px] text-ink">
              <Spinner className="text-accent" />
              {inv.stage in AGENT_LABEL ? `${AGENT_LABEL[inv.stage as AgentName]} is reading the evidence` : "Starting the agents"}
            </p>
            <p className="mt-2 max-w-[65ch] text-[13.5px] leading-relaxed text-muted">
              The report appears here when the review is done. Agents only read the repository; nothing in it runs. A
              typical change takes one to three minutes.
            </p>
          </section>
        ) : inv.status === "failed" ? (
          <EmptyState title="The investigation stopped" className="border-seed/40">
            <span className="text-seed">{inv.error}</span>
            <span className="mt-2 block">Tokens already spent are counted above.</span>
          </EmptyState>
        ) : (
          <Report inv={inv} onOpen={setSource} />
        )}
      </div>
      <AnimatePresence>
        {source && <SourceDrawer key="source" analysisId={inv.analysis_id} target={source} onClose={() => setSource(null)} />}
      </AnimatePresence>
    </>
  );
}

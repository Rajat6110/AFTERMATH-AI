"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Activity } from "lucide-react";
import { money, seconds, tokens } from "@/components/investigations/meta";
import { PageHeader, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";

type Summary = {
  total: number;
  by_status: Record<string, number>;
  failure_rate: number | null;
  median_ms: number | null;
  p90_ms: number | null;
};

type Recorded = { id: string; title: string; value: string; detail: string; target: string; met: boolean };
type Score = { precision: number; recall: number; scenarios?: number };

type Metrics = {
  scans: Summary;
  analyses: Summary;
  investigations: Summary & {
    cost_usd: number;
    median_cost_usd: number | null;
    tokens: number;
    by_provider: Record<string, number>;
  };
  generated_tests: {
    total: number;
    verdicts: Record<string, number>;
    ran: number;
    green_on_base_rate: number | null;
    catches_rate: number | null;
  };
  human_review: { reviewed: number; confirmed: number; rejected: number; mistake_rate: number | null };
  benchmarks: {
    measured?: Record<string, Score | { imports: Score; calls: Score }>;
    measured_at?: string | null;
    recorded?: Recorded[];
  };
  window: number;
};

const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

function Section({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-line bg-panel p-5">
      <h2 className="text-[15px] font-semibold text-ink">{title}</h2>
      {note && <p className="mt-1 text-[12.5px] leading-relaxed text-muted">{note}</p>}
      {children}
    </section>
  );
}

function Timing({ s, noun }: { s: Summary; noun: string }) {
  return (
    <>
      <StatRow label={`${noun} in the window`} value={s.total} />
      <StatRow label="Median time" value={seconds(s.median_ms)} />
      <StatRow label="90th percentile" value={seconds(s.p90_ms)} />
      <StatRow
        label="Failed"
        value={
          <span className={clsx(s.failure_rate && s.failure_rate > 0 && "text-seed")}>
            {s.by_status.failed ?? 0} ({pct(s.failure_rate)})
          </span>
        }
      />
    </>
  );
}

// Precision and recall share one bar: the darker part is the gap to 100%.
function ScoreBar({ label, score }: { label: string; score: Score }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-2">
      <span className="text-[13px] text-ink">{label}</span>
      <span className="text-[12.5px] text-muted tabular-nums">
        P {score.precision.toFixed(2)} · R {score.recall.toFixed(2)}
      </span>
      <div className="col-span-2 grid grid-cols-2 gap-2">
        {(["precision", "recall"] as const).map((k) => (
          <div key={k} className="h-1.5 overflow-hidden rounded-full bg-line" title={`${k} ${score[k]}`}>
            <div
              className={clsx("h-full rounded-full", score[k] >= 0.85 ? "bg-accent" : "bg-warn")}
              style={{ width: `${score[k] * 100}%` }}
            />
          </div>
        ))}
      </div>
    </div>
  );
}

const MEASURED_LABEL: Record<string, string> = {
  python_analyzer: "Python dependency edges",
  typescript_analyzer: "TypeScript dependency edges",
  python_impact: "Python change impact",
  typescript_impact: "TypeScript change impact",
};

export default function MetricsPage() {
  const q = useQuery({ queryKey: ["metrics"], queryFn: () => api.get<Metrics>("/api/metrics") });
  const d = q.data;
  const measured = d?.benchmarks.measured ?? {};
  const recorded = d?.benchmarks.recorded ?? [];
  const gt = d?.generated_tests;

  return (
    <>
      <PageHeader
        section="System"
        title="Metrics"
        icon={<Activity size={26} />}
        description="How this installation is doing, and how Aftermath scores on its benchmarks. Live numbers cover the most recent runs of each kind."
      />
      {d && (
        <div className="mt-5 grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div className="space-y-5">
            <section className="rounded-xl border border-line bg-panel p-5" data-testid="benchmarks">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-[15px] font-semibold text-ink">Benchmarks</h2>
                {d.benchmarks.measured_at && (
                  <span className="text-[12px] text-faint">measured {d.benchmarks.measured_at}</span>
                )}
              </div>
              <p className="mt-1 max-w-[75ch] text-[12.5px] leading-relaxed text-muted">
                Precision (P) and recall (R) against hand-labelled answers in <code className="font-mono">benchmarks/</code>. The
                test suite fails if impact recall drops below 0.85.
              </p>
              <div className="mt-3 grid gap-x-8 md:grid-cols-2">
                {Object.entries(measured).map(([key, v]) =>
                  "imports" in v ? (
                    <div key={key}>
                      <ScoreBar label={`${MEASURED_LABEL[key] ?? key}: imports`} score={v.imports} />
                      <ScoreBar label={`${MEASURED_LABEL[key] ?? key}: calls`} score={v.calls} />
                    </div>
                  ) : (
                    <ScoreBar
                      key={key}
                      label={`${MEASURED_LABEL[key] ?? key}${v.scenarios ? ` (${v.scenarios} changes)` : ""}`}
                      score={v}
                    />
                  ),
                )}
              </div>
              <ul className="mt-5 divide-y divide-line border-t border-line">
                {recorded.map((r) => (
                  <li key={r.id} className="grid gap-x-4 gap-y-1 py-3 sm:grid-cols-[minmax(0,1fr)_auto]">
                    <span className="text-[13.5px] text-ink">{r.title}</span>
                    <span className="flex items-baseline gap-2 sm:justify-end">
                      <span className={clsx("text-[15px] font-semibold tracking-[-0.01em] tabular-nums", r.met ? "text-ok" : "text-warn")}>{r.value}</span>
                      <span className="text-[11.5px] text-faint">target {r.target}</span>
                    </span>
                    <span className="max-w-[75ch] text-[12.5px] leading-relaxed text-muted sm:col-span-2">
                      {!r.met && <span className="text-warn">Target missed. </span>}
                      {r.detail}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </div>
          <aside className="space-y-4">
            <Section title="Repository scans">
              <Timing s={d.scans} noun="Scans" />
            </Section>
            <Section title="Change analyses">
              <Timing s={d.analyses} noun="Analyses" />
            </Section>
            <Section title="AI investigations">
              <Timing s={d.investigations} noun="Investigations" />
              <StatRow label="Spent in total" value={money(d.investigations.cost_usd)} />
              <StatRow label="Median cost" value={money(d.investigations.median_cost_usd)} />
              <StatRow label="Tokens" value={tokens(d.investigations.tokens)} />
            </Section>
            <Section
              title="Generated tests"
              note="Each approved test runs before and after the change in the sandbox."
            >
              <StatRow label="Ran in the sandbox" value={gt?.ran ?? 0} />
              <StatRow label="Green before the change" value={pct(gt?.green_on_base_rate)} />
              <StatRow label="Catch the change" value={pct(gt?.catches_rate)} />
              <StatRow label="Broken" value={gt?.verdicts.broken ?? 0} />
            </Section>
            <Section title="Human review" note="Findings people marked right or wrong.">
              <StatRow label="Reviewed findings" value={d.human_review.reviewed} />
              <StatRow label="Mistake rate" value={pct(d.human_review.mistake_rate)} />
            </Section>
          </aside>
        </div>
      )}
    </>
  );
}

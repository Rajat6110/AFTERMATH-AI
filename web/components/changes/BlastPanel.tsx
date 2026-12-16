"use client";

import clsx from "clsx";
import { Check, ChevronRight, Copy, FlaskConical } from "lucide-react";
import { useMemo, useState } from "react";
import type { AnalysisDetail, EvidenceStep, Finding, RiskFactor } from "@/lib/types";

export type OpenCode = (path: string, line?: number | null) => void;

const VERB: Record<string, string> = {
  calls: "calls",
  imports: "imports",
  inherits: "subclasses",
  subclass: "inherits from the class of",
  "uses-class": "uses the class of",
};

// Depth 1 at full strength, fading outwards: the same shades as the explorer overlay.
const RING = ["#ff9440", "#c07a4c", "#8a6a5a"];

function short(label: string | null) {
  if (!label) return "?";
  const i = label.lastIndexOf(":");
  return i >= 0 ? label.slice(i + 1) || label.slice(0, i) : label;
}

/** Concentric rings: the changed files at the core, one ring per depth. */
function BlastRings({ seeds, byDepth, maxDepth }: { seeds: number; byDepth: number[]; maxDepth: number }) {
  const size = 156;
  const c = size / 2;
  const radii = [34, 52, 70];
  const total = byDepth.reduce((a, b) => a + b, 0);
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${seeds} changed files reach ${total} files`}>
      {radii.slice(0, maxDepth).map((r, i) => {
        const n = byDepth[i] ?? 0;
        return (
          <circle
            key={r}
            cx={c}
            cy={c}
            r={r}
            fill="none"
            stroke={n ? RING[i] : "var(--color-line)"}
            strokeOpacity={n ? 0.9 - i * 0.18 : 1}
            strokeWidth={n ? Math.min(13, 3 + Math.log2(1 + n) * 2.2) : 1}
            strokeDasharray={n ? undefined : "2 4"}
          />
        );
      })}
      <circle cx={c} cy={c} r={17} fill="#ff5a4e" fillOpacity={0.16} stroke="#ff5a4e" strokeWidth={1.5} />
      <text x={c} y={c + 5} textAnchor="middle" className="fill-ink font-mono text-[14px]">
        {seeds}
      </text>
    </svg>
  );
}

function RiskMeter({ score, level, factors }: { score: number; level: "low" | "medium" | "high"; factors: RiskFactor[] }) {
  const tone = { high: "bg-seed", medium: "bg-warn", low: "bg-ok" }[level];
  const text = { high: "text-seed", medium: "text-warn", low: "text-ok" }[level];
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <span className={clsx("text-[13px] font-semibold capitalize", text)}>{level} risk</span>
        <span className="font-mono text-[13px] text-ink tabular-nums">
          {score}
          <span className="text-faint">/100</span>
        </span>
      </div>
      <div className="relative mt-2 h-1.5 rounded-full bg-line">
        <div className={clsx("h-full rounded-full", tone)} style={{ width: `${Math.max(2, score)}%` }} />
        {/* Level thresholds */}
        <span className="absolute top-[-3px] h-3 w-px bg-line-strong" style={{ left: "25%" }} />
        <span className="absolute top-[-3px] h-3 w-px bg-line-strong" style={{ left: "50%" }} />
      </div>
      <ul className="mt-3 space-y-2.5" data-testid="risk-factors">
        {factors.map((f) => (
          <li key={f.key} title={f.detail}>
            <div className="flex items-baseline justify-between gap-2 text-[12.5px]">
              <span className={f.points ? "text-ink" : "text-muted"}>{f.name}</span>
              <span className="font-mono text-[12px] tabular-nums text-muted">
                <span className={f.points ? "text-ink" : ""}>{f.points}</span>/{f.max}
              </span>
            </div>
            <div className="mt-1 h-1 rounded-full bg-line">
              <div className="h-full rounded-full bg-muted/70" style={{ width: `${(f.points / f.max) * 100}%` }} />
            </div>
            <p className="mt-1 text-[11.5px] leading-snug text-faint">{f.detail}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Chain({ finding, onOpenCode }: { finding: Finding; onOpenCode: OpenCode }) {
  const steps = finding.evidence;
  const seed = steps[0]?.to;
  return (
    <ol className="mt-2 ml-1.5 border-l border-line-strong pl-4" data-testid="evidence-chain">
      {seed && (
        <li className="relative pb-2.5">
          <span className="absolute top-1.5 -left-[21px] h-2 w-2 rounded-full bg-seed" />
          <span className="font-mono text-[12px] text-seed">{short(seed)}</span>
          <span className="text-[12px] text-muted"> was changed</span>
        </li>
      )}
      {steps.map((s: EvidenceStep, i) => (
        <li key={i} className="relative pb-2.5 last:pb-0">
          <span
            className={clsx("absolute top-1.5 -left-[21px] h-2 w-2 rounded-full", s.inferred ? "border border-blast bg-panel" : "bg-blast")}
          />
          <p className="text-[12px] leading-snug">
            <span className="font-mono text-ink">{short(s.from)}</span>{" "}
            <span className="text-muted">{VERB[s.via ?? ""] ?? s.via}</span>{" "}
            <span className="font-mono text-ink">{short(s.to)}</span>
            {s.inferred && <span className="ml-1.5 text-[11px] text-faint">(inferred)</span>}
          </p>
          <button
            onClick={() => onOpenCode(s.path, s.line)}
            className="mt-0.5 block max-w-full truncate font-mono text-[11px] text-accent hover:underline"
            title="Open the source at this line"
          >
            {s.path}
            {s.line ? `:${s.line}` : ""}
          </button>
          {s.evidence && (
            <code className="mt-1 block truncate rounded border border-line bg-bg px-2 py-1 font-mono text-[11px] text-muted">
              {s.evidence.trim()}
            </code>
          )}
        </li>
      ))}
    </ol>
  );
}

function FindingRow({ f, onOpenCode }: { f: Finding; onOpenCode: OpenCode }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="border-b border-line/60 last:border-0" data-testid="finding">
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 py-2 text-left hover:text-ink"
        title={f.explanation}
      >
        <ChevronRight size={13} className={clsx("shrink-0 text-faint transition-transform", open && "rotate-90")} />
        {f.is_test && <FlaskConical size={12} className="shrink-0 text-info" aria-label="Test file" />}
        <span className="min-w-0 flex-1 truncate font-mono text-[12px] text-ink" dir="rtl">
          {f.path}
        </span>
        {f.severity === "breaking" ? (
          <span className="shrink-0 rounded border border-seed/40 px-1.5 text-[10.5px] font-medium text-seed">breaking</span>
        ) : !f.confirmed ? (
          <span className="shrink-0 rounded border border-line-strong px-1.5 text-[10.5px] text-faint">inferred</span>
        ) : null}
      </button>
      {open && (
        <div className="pb-3 pl-5">
          <p className="text-[12px] leading-relaxed text-muted">{f.explanation}</p>
          <Chain finding={f} onOpenCode={onOpenCode} />
          {f.symbols.length > 0 && (
            <p className="mt-2 text-[11.5px] text-faint">
              Reached here: <span className="font-mono text-muted">{f.symbols.slice(0, 6).join(", ")}</span>
              {f.symbols.length > 6 && ` and ${f.symbols.length - 6} more`}
            </p>
          )}
        </div>
      )}
    </li>
  );
}

const CAP = 12;

function MoreButton({ open, hidden, onClick, label = "more" }: { open: boolean; hidden: number; onClick: () => void; label?: string }) {
  return (
    <button onClick={onClick} className="mt-2 text-[12px] text-accent hover:underline" aria-expanded={open}>
      {open ? "Show fewer" : `Show ${hidden} ${label}`}
    </button>
  );
}

/** One depth of the cone: confirmed links first; inferred ones folded away until asked for. */
function DepthGroup({ depth, items, onOpenCode }: { depth: number; items: Finding[]; onOpenCode: OpenCode }) {
  const [all, setAll] = useState(false);
  const [inferred, setInferred] = useState(false);
  const confirmed = items.filter((f) => f.confirmed);
  const guessed = items.filter((f) => !f.confirmed);
  const shown = all ? confirmed : confirmed.slice(0, CAP);
  return (
    <div className="mt-3">
      <p className="flex items-center gap-2 text-[12px] font-medium" style={{ color: RING[Math.min(depth, 3) - 1] }}>
        {depth === 1 ? "Direct: uses what changed" : `${depth} files away`}
        <span className="font-mono text-faint">{items.length}</span>
      </p>
      <ul className="mt-1">
        {shown.map((f) => (
          <FindingRow key={f.id} f={f} onOpenCode={onOpenCode} />
        ))}
      </ul>
      {confirmed.length > CAP && <MoreButton open={all} hidden={confirmed.length - CAP} onClick={() => setAll(!all)} />}
      {guessed.length > 0 && (
        <div className="mt-1">
          <button
            onClick={() => setInferred(!inferred)}
            aria-expanded={inferred}
            className="text-left text-[12px] text-muted hover:text-ink"
            title="Reached only through a guessed link, such as a method called on an instance of a changed class"
          >
            {inferred ? "Hide" : "Show"} {guessed.length} inferred
          </button>
          {inferred && (
            <ul className="mt-1">
              {guessed.map((f) => (
                <FindingRow key={f.id} f={f} onOpenCode={onOpenCode} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      onClick={() => {
        navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1400);
        });
      }}
      className="flex items-center gap-1 text-[12px] text-muted hover:text-accent"
      aria-label="Copy the pytest command"
    >
      {done ? <Check size={13} className="text-ok" /> : <Copy size={13} />}
      {done ? "Copied" : "Copy"}
    </button>
  );
}

export function BlastPanel({ a, onOpenCode }: { a: AnalysisDetail; onOpenCode: OpenCode }) {
  const s = a.summary ?? {};
  const maxDepth = s.max_depth ?? 3;
  const groups = useMemo(() => {
    const g = new Map<number, Finding[]>();
    for (const f of a.findings) g.set(f.depth, [...(g.get(f.depth) ?? []), f]);
    return [...g.entries()].sort((x, y) => x[0] - y[0]);
  }, [a.findings]);
  const byDepth = Array.from({ length: maxDepth }, (_, i) => a.findings.filter((f) => f.depth === i + 1).length);
  const seeds = a.files.filter((f) => f.analysed).length;
  const testCmd = `pytest ${a.tests.map((t) => t.test_path).join(" ")}`;
  const [allTests, setAllTests] = useState(false);

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-line bg-panel p-5" aria-label="Blast radius">
        <h2 className="text-[15px] font-semibold text-ink">Blast radius</h2>
        <div className="mt-3 flex items-center gap-4">
          <BlastRings seeds={seeds} byDepth={byDepth} maxDepth={maxDepth} />
          <dl className="min-w-0 flex-1 space-y-2 text-[12.5px]">
            <div className="flex items-baseline justify-between gap-2">
              <dt className="flex items-center gap-2 text-muted">
                <span className="h-2 w-2 rounded-full bg-seed" /> Changed
              </dt>
              <dd className="font-mono text-ink tabular-nums">{seeds}</dd>
            </div>
            {byDepth.map((n, i) => (
              <div key={i} className="flex items-baseline justify-between gap-2">
                <dt className="flex items-center gap-2 text-muted">
                  <span className="h-2 w-2 rounded-full" style={{ background: RING[i] }} />
                  {i === 0 ? "Direct" : `${i + 1} files away`}
                </dt>
                <dd className="font-mono text-ink tabular-nums" data-testid={`depth-${i + 1}`}>
                  {n}
                </dd>
              </div>
            ))}
            <div className="flex items-baseline justify-between gap-2 border-t border-line pt-2">
              <dt className="text-muted">Tests to run</dt>
              <dd className="font-mono text-ink tabular-nums">{a.tests.length}</dd>
            </div>
          </dl>
        </div>
        {s.truncated && (
          <p className="mt-3 text-[12px] text-warn">The cone was cut off at its size limit; more files may be affected.</p>
        )}
      </section>

      {a.risk_level && a.risk_score != null && (
        <section className="rounded-xl border border-line bg-panel p-5" aria-label="Risk">
          <RiskMeter score={a.risk_score} level={a.risk_level} factors={a.risk_factors} />
        </section>
      )}

      <section className="rounded-xl border border-line bg-panel p-5" aria-label="Affected files">
        <h2 className="text-[15px] font-semibold text-ink">Affected files</h2>
        {groups.length === 0 ? (
          <p className="mt-2 text-[13px] leading-relaxed text-muted">
            Nothing else in the graph depends on what changed
            {a.changed_symbols.every((c) => c.change_kind === "cosmetic") && a.changed_symbols.length > 0
              ? ": every change is cosmetic (comments, docstrings, formatting)."
              : "."}
          </p>
        ) : (
          groups.map(([depth, items]) => <DepthGroup key={depth} depth={depth} items={items} onOpenCode={onOpenCode} />)
        )}
      </section>

      <section className="rounded-xl border border-line bg-panel p-5" aria-label="Recommended tests">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[15px] font-semibold text-ink">Recommended tests</h2>
          {a.tests.length > 0 && <CopyButton text={testCmd} />}
        </div>
        {a.tests.length === 0 ? (
          <p className="mt-2 text-[13px] leading-relaxed text-muted">No test file imports, calls or tests anything this change reaches.</p>
        ) : (
          <>
            <code className="mt-2 block max-h-20 overflow-y-auto rounded-lg border border-line bg-bg px-3 py-2 font-mono text-[11.5px] break-all text-muted">
              {testCmd}
            </code>
            <ul className="mt-3 space-y-1.5" data-testid="recommended-tests">
              {(allTests ? a.tests : a.tests.slice(0, CAP)).map((t) => (
                <li key={t.id} className="flex items-baseline gap-2 text-[12px]" title={t.rationale}>
                  <span className="w-5 shrink-0 text-right font-mono text-faint">{t.depth}</span>
                  <button onClick={() => onOpenCode(t.test_path)} className="min-w-0 truncate text-left font-mono text-ink hover:text-accent">
                    {t.test_path}
                  </button>
                </li>
              ))}
            </ul>
            {a.tests.length > CAP && (
              <MoreButton open={allTests} hidden={a.tests.length - CAP} onClick={() => setAllTests(!allTests)} />
            )}
            <p className="mt-2 text-[11.5px] text-faint">Ordered by distance from the change. Hover a test for the reason it was picked.</p>
          </>
        )}
      </section>
    </div>
  );
}

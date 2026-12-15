"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Flame, Repeat2, Search, Waypoints, X, Zap } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { BlastADiff } from "@/components/changes/BlastADiff";
import { analysisTitle, RiskChip } from "@/components/changes/meta";
import { GRAPH_COLORS } from "@/components/explorer/colors";
import type { BlastOverlay } from "@/components/explorer/GraphCanvas";
import { DependencyMatrix } from "@/components/explorer/DependencyMatrix";
import { FileInspector, NothingSelected, type OpenCode, SymbolInspector } from "@/components/explorer/Inspector";
import { FilePreview } from "@/components/repos/FilePreview";
import { Button, Card, EmptyState, PageHeader, Spinner, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAnalysis, useRepos } from "@/lib/hooks";
import type { AnalysisCone, GraphLevel, GraphView, HotFile, Repo, RepoHealth, SymbolHit } from "@/lib/types";

// WebGL only exists in the browser.
const GraphCanvas = dynamic(() => import("@/components/explorer/GraphCanvas"), {
  ssr: false,
  loading: () => <div className="grid h-full place-items-center text-[13px] text-muted">Loading renderer…</div>,
});

const LIMITS = [150, 300, 600, 1500, 3000];

export default function ExplorerPage() {
  return (
    <Suspense fallback={<div className="h-40 animate-pulse rounded-xl bg-panel" />}>
      <Explorer />
    </Suspense>
  );
}

function scoreTone(score: number) {
  return score >= 80 ? "text-ok" : score >= 60 ? "text-warn" : "text-seed";
}

function HealthDial({ score }: { score: number }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  return (
    <svg width="68" height="68" viewBox="0 0 68 68" className={scoreTone(score)} aria-label={`Health ${score} of 100`}>
      <circle cx="34" cy="34" r={r} fill="none" stroke="var(--color-line)" strokeWidth="6" />
      <circle
        cx="34"
        cy="34"
        r={r}
        fill="none"
        stroke="currentColor"
        strokeWidth="6"
        strokeLinecap="round"
        strokeDasharray={`${(c * score) / 100} ${c}`}
        transform="rotate(-90 34 34)"
      />
      <text x="34" y="39" textAnchor="middle" className="fill-ink font-mono text-[16px]">
        {score}
      </text>
    </svg>
  );
}

function Legend({ level, blast }: { level: GraphLevel; blast: boolean }) {
  const items = blast
    ? [
        { color: GRAPH_COLORS.seed, label: "Changed" },
        { color: GRAPH_COLORS.blast, label: "Blast cone" },
        { color: GRAPH_COLORS.blast, label: "Reaches", line: true },
        { color: GRAPH_COLORS.selected, label: "Selected" },
      ]
    : [
    { color: GRAPH_COLORS.hot, label: level === "file" ? "Hot file" : "Hot symbol" },
    { color: GRAPH_COLORS.selected, label: "Selected" },
    { color: GRAPH_COLORS.importedBy, label: level === "file" ? "Imported by" : "Used by", line: true },
    { color: GRAPH_COLORS.imports, label: level === "file" ? "Imports" : "Uses", line: true },
    { color: GRAPH_COLORS.cycle, label: "Import cycle" },
    { color: GRAPH_COLORS.test, label: "Test file" },
      ].filter((i) => level === "file" || i.color !== GRAPH_COLORS.cycle);
  return (
    <div className="pointer-events-none absolute top-3 left-3 flex flex-wrap gap-x-3.5 gap-y-1 rounded-lg border border-line bg-panel/85 px-3 py-2 backdrop-blur">
      {items.map((i) => (
        <span key={i.label} className="flex items-center gap-1.5 text-[11.5px] text-muted">
          <span
            className={i.line ? "h-0.5 w-3.5 rounded" : "h-2 w-2 rounded-full"}
            style={{ background: i.color }}
          />
          {i.label}
        </span>
      ))}
    </div>
  );
}

function Explorer() {
  const params = useSearchParams();
  const router = useRouter();
  const repos = useRepos();
  const ready = useMemo(() => (repos.data ?? []).filter((r) => r.latest_revision), [repos.data]);
  const repoId = Number(params.get("repo")) || ready[0]?.id || 0;
  const repo: Repo | undefined = ready.find((r) => r.id === repoId);
  const level: GraphLevel = params.get("level") === "symbol" ? "symbol" : "file";
  const selected = params.get("node");
  const matrixView = params.get("view") === "matrix";
  const folder = params.get("folder");
  const analysisId = Number(params.get("analysis")) || 0;
  const analysis = useAnalysis(analysisId);
  const overlayReady = analysis.data?.status === "done" && analysis.data.repository_id === repoId;

  const [limit, setLimit] = useState(300);
  const [includeTests, setIncludeTests] = useState(true);
  const [showCycles, setShowCycles] = useState(false);
  const [query, setQuery] = useState("");
  const [focusTick, setFocusTick] = useState(0);
  const [code, setCode] = useState<{ path: string; line?: number | null } | null>(null);

  const setParams = useCallback(
    (next: Record<string, string | null>) => {
      const p = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(next)) {
        if (v === null) p.delete(k);
        else p.set(k, v);
      }
      router.replace(`/explorer?${p.toString()}`, { scroll: false });
    },
    [params, router],
  );

  const revId = repo?.latest_revision?.id;
  const graph = useQuery({
    queryKey: ["graph", repoId, revId, level, limit, includeTests, overlayReady ? analysisId : 0, folder],
    queryFn: () =>
      api.get<GraphView>(
        `/api/repos/${repoId}/graph?level=${level}&max=${limit}&include_tests=${includeTests}` +
          (overlayReady && level === "file" ? `&analysis=${analysisId}` : "") +
          (folder ? `&folder=${encodeURIComponent(folder)}` : ""),
      ),
    // With an analysis in the URL, wait for it so the graph is fetched once, with its cone.
    enabled: !!revId && (!analysisId || !analysis.isLoading),
    staleTime: Infinity,
  });
  const cone = useQuery({
    queryKey: ["cone", analysisId],
    queryFn: () => api.get<AnalysisCone>(`/api/analyses/${analysisId}/cone`),
    enabled: overlayReady,
    staleTime: Infinity,
  });
  const blast: BlastOverlay | null = useMemo(() => {
    if (!cone.data || level !== "file") return null;
    return {
      seeds: new Set(cone.data.seeds),
      // Files reached only through inferred links are drawn one shade fainter.
      depth: new Map(cone.data.affected.map((f) => [f.path, f.depth + (f.confirmed ? 0 : 1)])),
    };
  }, [cone.data, level]);
  const health = useQuery({
    queryKey: ["repo-health", repoId, revId],
    queryFn: () => api.get<RepoHealth>(`/api/repos/${repoId}/health`),
    enabled: !!revId,
  });
  const hot = useQuery({
    queryKey: ["hotfiles", repoId, revId],
    queryFn: () => api.get<HotFile[]>(`/api/repos/${repoId}/hotfiles?limit=8`),
    enabled: !!revId,
  });
  const cycles = useQuery({
    queryKey: ["cycles", repoId, revId],
    queryFn: () => api.get<string[][]>(`/api/repos/${repoId}/cycles`),
    enabled: !!revId,
  });
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 200);
    return () => clearTimeout(t);
  }, [query]);
  const symbolHits = useQuery({
    queryKey: ["symbol-search", repoId, debounced],
    queryFn: () => api.get<SymbolHit[]>(`/api/repos/${repoId}/symbols?q=${encodeURIComponent(debounced)}&limit=8`),
    enabled: !!revId && debounced.length >= 2,
  });

  const view = graph.data;
  const nodeIds = useMemo(() => new Set(view?.nodes.map((n) => n.id)), [view]);
  const hotIds = useMemo(() => new Set(view?.nodes.filter((n) => n.hot).map((n) => n.id)), [view]);

  const select = useCallback(
    (id: string | null, fly = false) => {
      setParams({ node: id });
      if (fly && id) setFocusTick((t) => t + 1);
    },
    [setParams],
  );
  const openCode: OpenCode = useCallback((path, line) => setCode({ path, line }), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (code) setCode(null);
        else if (selected) select(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [code, selected, select]);

  if (repos.isLoading) return <div className="h-40 animate-pulse rounded-xl bg-panel" />;
  if (!ready.length)
    return (
      <>
        <PageHeader section="Cartography" title="Dependency explorer" icon={<Waypoints size={26} />} />
        <EmptyState
          title="No scanned repositories yet"
          action={
            <Link href="/">
              <Button variant="primary">Connect a repository</Button>
            </Link>
          }
        >
          Connect a repository on the overview. Once its first scan finishes, its dependency graph appears here.
        </EmptyState>
      </>
    );

  const stats = view?.stats;
  const h = health.data;

  return (
    <>
      <PageHeader
        section="Cartography"
        title="Dependency explorer"
        icon={<Waypoints size={26} />}
        description="Every Python, JavaScript and TypeScript file and the imports, calls and subclasses between them. Each edge links to the line that created it."
        actions={
          <select
            value={repoId}
            onChange={(e) => {
              setQuery("");
              router.replace(`/explorer?repo=${e.target.value}`);
            }}
            aria-label="Repository"
            className="h-9 rounded-lg border border-line-strong bg-panel-2 px-3 font-mono text-[13px] text-ink"
          >
            {ready.map((r) => (
              <option key={r.id} value={r.id}>
                {r.full_name}
              </option>
            ))}
          </select>
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-line-strong bg-panel-2 p-0.5" role="tablist" aria-label="Graph level">
          {(["file", "symbol", "matrix"] as const).map((l) => {
            const active = l === "matrix" ? matrixView : !matrixView && level === l;
            return (
              <button
                key={l}
                role="tab"
                aria-selected={active}
                onClick={() =>
                  setParams(
                    l === "matrix"
                      ? { view: "matrix", node: null }
                      : { view: null, level: l === "file" ? null : l, node: null },
                  )
                }
                className={clsx(
                  "h-7 rounded-md px-3 text-[13px] font-medium",
                  active ? "bg-accent text-bg" : "text-muted hover:text-ink",
                )}
              >
                {l === "file" ? "Files" : l === "symbol" ? "Symbols" : "Matrix"}
              </button>
            );
          })}
        </div>

        <div className="relative min-w-[260px] flex-1 md:max-w-md">
          <Search size={14} className="absolute top-1/2 left-3 -translate-y-1/2 text-faint" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={level === "file" ? "Find a file, class or function" : "Find a symbol"}
            aria-label="Search the graph"
            className="h-9 w-full rounded-lg border border-line-strong bg-panel-2 pr-8 pl-9 text-[13px] text-ink placeholder:text-faint focus:border-accent/60 focus:outline-none"
          />
          {query && (
            <button
              onClick={() => setQuery("")}
              aria-label="Clear search"
              className="absolute top-1/2 right-2.5 -translate-y-1/2 text-faint hover:text-ink"
            >
              <X size={14} />
            </button>
          )}
          {debounced.length >= 2 && query && (symbolHits.data?.length ?? 0) > 0 && (
            <ul className="absolute top-full right-0 left-0 z-20 mt-1 overflow-hidden rounded-lg border border-line-strong bg-panel shadow-2xl shadow-black/50">
              {symbolHits.data!.map((s) => (
                <li key={s.id}>
                  <button
                    onClick={() => {
                      setQuery("");
                      if (level === "symbol") select(String(s.id), nodeIds.has(String(s.id)));
                      else {
                        select(s.path, nodeIds.has(s.path));
                        if (s.kind !== "module") openCode(s.path, s.start_line);
                      }
                    }}
                    className="flex w-full items-baseline gap-2 px-3 py-1.5 text-left hover:bg-panel-2"
                  >
                    <span className="w-14 shrink-0 text-[11px] text-faint">{s.kind}</span>
                    <span className="truncate font-mono text-[12.5px] text-ink">{s.name}</span>
                    <span className="ml-auto truncate font-mono text-[11px] text-faint">
                      {s.path}:{s.start_line}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <label className="flex h-9 cursor-pointer items-center gap-2 rounded-lg border border-line-strong bg-panel-2 px-3 text-[13px] text-muted select-none">
          <input type="checkbox" checked={includeTests} onChange={(e) => setIncludeTests(e.target.checked)} className="accent-accent" />
          Tests
        </label>
        <button
          onClick={() => setShowCycles(!showCycles)}
          aria-pressed={showCycles}
          disabled={!cycles.data?.length}
          className={clsx(
            "flex h-9 items-center gap-2 rounded-lg border px-3 text-[13px] disabled:opacity-40",
            showCycles ? "border-warn/50 bg-warn/10 text-warn" : "border-line-strong bg-panel-2 text-muted hover:text-ink",
          )}
        >
          <Repeat2 size={14} />
          Cycles {cycles.data ? `(${cycles.data.length})` : ""}
        </button>
        <select
          value={limit}
          onChange={(e) => setLimit(Number(e.target.value))}
          aria-label="Maximum nodes"
          className="h-9 rounded-lg border border-line-strong bg-panel-2 px-2 text-[13px] text-muted"
        >
          {LIMITS.map((l) => (
            <option key={l} value={l}>
              Top {l.toLocaleString()}
            </option>
          ))}
        </select>
        {folder && (
          <span className="flex h-9 items-center gap-2 rounded-lg border border-accent/40 bg-accent/10 px-3 font-mono text-[12.5px] text-accent">
            {folder}/
            <button onClick={() => setParams({ folder: null })} aria-label="Show every folder" className="text-accent/70 hover:text-ink">
              <X size={13} />
            </button>
          </span>
        )}
        {stats && (
          <span className="ml-auto text-[12px] text-muted" data-testid="shown-count">
            Showing {stats.shown.toLocaleString()} of {stats.total.toLocaleString()} {level === "file" ? "files" : "symbols"}
          </span>
        )}
      </div>

      <div className="grid gap-4 lg:h-[calc(100vh-16.5rem)] lg:min-h-[620px] lg:grid-cols-[264px_minmax(0,1fr)_360px]">
        {/* Left: stats, health and hot files */}
        <div className="flex min-h-0 flex-col gap-4 overflow-y-auto">
          <Card title="Stats" bodyClassName="pt-1">
            <StatRow label="Source files" value={(h?.summary.files ?? 0).toLocaleString()} />
            <StatRow label="Dependencies" value={(h?.summary.edges ?? 0).toLocaleString()} />
            <StatRow label="Symbols" value={(h?.summary.symbols ?? 0).toLocaleString()} />
            <StatRow label="External packages" value={h?.summary.external_packages ?? 0} />
            <StatRow label="Import cycles" value={h?.summary.cycles ?? 0} />
            <StatRow label="Unparseable" value={h?.summary.parse_failed ?? 0} />
            {(h?.summary.parse_partial ?? 0) > 0 && (
              <StatRow label="Partly parsed" value={h?.summary.parse_partial ?? 0} hint="small syntax gaps" />
            )}
          </Card>
          {h && (
            <Card title="Structural health" bodyClassName="pt-2">
              <div className="flex items-center gap-3">
                <HealthDial score={h.score} />
                <p className="text-[12px] leading-relaxed text-muted">
                  A heuristic from 100. Every point lost is listed below.
                </p>
              </div>
              <ul className="mt-3 space-y-2" data-testid="health-factors">
                {h.factors.length === 0 && <li className="text-[12px] text-ok">Nothing lost.</li>}
                {h.factors.map((f) => (
                  <li key={f.name} className="text-[12px]" title={f.detail}>
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-ink">{f.name}</span>
                      <span className="font-mono text-seed">−{f.penalty}</span>
                    </div>
                    <p className="mt-0.5 leading-snug text-faint">{f.detail}</p>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <Card title="Hot files" subtitle="Most imported by other files" bodyClassName="pt-2">
            <ul data-testid="hot-files">
              {(hot.data ?? []).map((f) => (
                <li key={f.path}>
                  <button
                    onClick={() => {
                      if (level !== "file") setParams({ level: null, node: f.path });
                      else select(f.path, true);
                    }}
                    className={clsx(
                      "flex w-full items-center gap-2 rounded-md px-1.5 py-1.5 text-left hover:bg-panel-2",
                      selected === f.path && "bg-panel-2",
                    )}
                    title={f.path}
                  >
                    <Flame size={13} className={f.in_cycle ? "shrink-0 text-warn" : "shrink-0 text-accent"} />
                    <span className="min-w-0 flex-1 truncate font-mono text-[12px] text-ink" dir="rtl">
                      {f.path}
                    </span>
                    <span className="font-mono text-[12px] text-muted tabular-nums">{f.importers}</span>
                  </button>
                </li>
              ))}
              {hot.data?.length === 0 && <li className="text-[13px] text-faint">No file is imported by another.</li>}
            </ul>
          </Card>
          {(cycles.data?.length ?? 0) > 0 && (
            <Card title="Import cycles" subtitle="Files that load each other" bodyClassName="pt-2">
              <ol className="space-y-2" data-testid="cycle-list">
                {cycles.data!.slice(0, 20).map((cycle, i) => (
                  <li key={cycle.join("|")}>
                    <button
                      onClick={() => {
                        setShowCycles(true);
                        if (matrixView || level !== "file") setParams({ view: null, level: null, node: cycle[0] });
                        else select(cycle[0], true);
                      }}
                      className="w-full rounded-md px-1.5 py-1 text-left hover:bg-panel-2"
                    >
                      <span className="flex items-baseline gap-2 text-[11.5px] text-warn">
                        <Repeat2 size={12} className="shrink-0 translate-y-[2px]" />
                        Cycle {i + 1} · {cycle.length} files
                      </span>
                      <span className="mt-0.5 block font-mono text-[11.5px] leading-snug break-all text-muted">
                        {cycle.map((p) => p.split("/").pop()).join(" → ")} → {cycle[0].split("/").pop()}
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
            </Card>
          )}
        </div>

        {/* Centre: the graph */}
        <section className="relative min-h-[520px] overflow-hidden rounded-xl border border-line bg-bg">
          {matrixView ? (
            <DependencyMatrix
              repoId={repoId}
              onPickFolder={(f) => setParams({ view: null, level: null, node: null, folder: f })}
            />
          ) : graph.isError ? (
            <div className="grid h-full place-items-center p-6 text-sm text-seed">Could not load the graph.</div>
          ) : !view ? (
            <div className="grid h-full place-items-center text-[13px] text-muted">Loading graph…</div>
          ) : view.nodes.length === 0 ? (
            <div className="grid h-full place-items-center p-8">
              <EmptyState title={level === "file" ? "No analysable files" : "No symbol relationships"} className="max-w-md">
                {level === "file"
                  ? "Aftermath maps Python, JavaScript and TypeScript. This repository has no files in those languages that could be analysed."
                  : "No calls or subclassing between symbols were resolved in this repository."}
              </EmptyState>
            </div>
          ) : (
            <>
              <GraphCanvas
                view={view}
                selected={selected && nodeIds.has(selected) ? selected : null}
                onSelect={(id) => select(id)}
                cycles={level === "file" ? (cycles.data ?? []) : []}
                showCycles={showCycles}
                query={query}
                focusTick={focusTick}
                blast={blast}
              />
              <Legend level={level} blast={!!blast} />
              {analysisId > 0 && (
                <div
                  className="absolute right-16 bottom-3 left-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-blast/40 bg-panel/90 px-3 py-2 backdrop-blur md:left-auto md:max-w-[520px]"
                  data-testid="blast-banner"
                >
                  <Zap size={14} className="shrink-0 text-blast" />
                  {!analysis.data || analysis.data.status === "queued" || analysis.data.status === "running" ? (
                    <span className="flex items-center gap-2 text-[12.5px] text-muted">
                      <Spinner className="text-blast" /> Analysing the change…
                    </span>
                  ) : analysis.data.status === "failed" ? (
                    <span className="text-[12.5px] text-seed">The analysis failed: {analysis.data.error}</span>
                  ) : (
                    <>
                      <span className="min-w-0 flex-1 truncate text-[12.5px] text-ink">{analysisTitle(analysis.data)}</span>
                      <RiskChip level={analysis.data.risk_level} />
                      <span className="text-[12px] text-muted">
                        <span className="font-mono text-blast">{cone.data?.affected.length ?? 0}</span> affected
                        {level !== "file" && " · switch to Files to see the cone"}
                      </span>
                      <Link href={`/changes/${analysisId}`} className="text-[12px] text-accent hover:underline">
                        Details
                      </Link>
                    </>
                  )}
                  <button onClick={() => setParams({ analysis: null })} aria-label="Clear the blast cone" className="text-faint hover:text-ink">
                    <X size={14} />
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        {/* Right: inspector */}
        <aside className="min-h-0 overflow-y-auto rounded-xl border border-line bg-panel" aria-label="Inspector">
          {!selected ? (
            <NothingSelected level={level}>
              <BlastADiff repoId={repoId} onOverlay={(id) => setParams({ analysis: String(id), node: null, level: null })} />
            </NothingSelected>
          ) : level === "file" ? (
            <FileInspector
              key={selected}
              repoId={repoId}
              path={selected}
              hot={hotIds.has(selected)}
              onClose={() => select(null)}
              onSelectPath={(p) => select(p, nodeIds.has(p))}
              onOpenCode={openCode}
            />
          ) : (
            <SymbolInspector
              key={selected}
              repoId={repoId}
              symbolId={selected}
              onClose={() => select(null)}
              onSelectSymbol={(id) => select(id, nodeIds.has(id))}
              onOpenCode={openCode}
            />
          )}
        </aside>
      </div>

      {code && (
        <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onClick={() => setCode(null)}>
          <div
            className="flex h-full w-full max-w-3xl flex-col p-3"
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-label={`Source of ${code.path}`}
          >
            <FilePreview
              repoId={repoId}
              file={{ path: code.path, language: "Python", size: 0, loc: 0, excluded_reason: null, parse_status: "ok" }}
              highlightLine={code.line}
              onClose={() => setCode(null)}
              fill
            />
          </div>
        </div>
      )}
    </>
  );
}

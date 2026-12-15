"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Box, Braces, FlaskConical, Package, Repeat2, UserRound, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { EmptyState, Pill } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import type { EdgeRow, FileDetail, GraphLevel, SymbolDetail } from "@/lib/types";

export type OpenCode = (path: string, line?: number | null) => void;

const CONFIDENCE: Record<EdgeRow["confidence"], string> = {
  high: "bg-ok",
  medium: "bg-warn",
  low: "bg-faint",
};

function groupBy<T>(xs: T[], key: (x: T) => string): [string, T[]][] {
  const m = new Map<string, T[]>();
  for (const x of xs) {
    const k = key(x);
    m.set(k, [...(m.get(k) ?? []), x]);
  }
  return [...m.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
}

function Section({
  title,
  count,
  children,
  testId,
}: {
  title: string;
  count?: number;
  children: ReactNode;
  testId?: string;
}) {
  return (
    <section className="border-t border-line px-4 py-3.5" data-testid={testId}>
      <h3 className="mb-2 flex items-baseline justify-between text-[12px] font-semibold uppercase tracking-[0.08em] text-muted">
        {title}
        {count !== undefined && <span className="font-mono text-[11px] text-faint">{count}</span>}
      </h3>
      {children}
    </section>
  );
}

type Ownership = {
  codeowners: { file: string; owners: string[]; pattern: string | null; line: number | null } | null;
  authors: { name: string; commits: number; last: string }[];
  commits: number;
  last_changed: string | null;
};

const days = (iso: string) => {
  const d = Math.round((Date.now() - new Date(iso).getTime()) / 86_400_000);
  return d <= 0 ? "today" : d === 1 ? "yesterday" : d < 60 ? `${d} days ago` : `${Math.round(d / 30)} months ago`;
};

/** CODEOWNERS owners for the file, and who changed it most in the fetched history. */
function OwnershipSection({ repoId, path }: { repoId: number; path: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["ownership", repoId, path],
    queryFn: () => api.get<Ownership>(`/api/repos/${repoId}/ownership?path=${encodeURIComponent(path)}`),
    staleTime: 60_000,
  });
  return (
    <Section title="Ownership" testId="inspector-ownership">
      {isLoading || !data ? (
        <div className="h-10 animate-pulse rounded-md bg-panel-2" />
      ) : (
        <>
          {data.codeowners ? (
            data.codeowners.owners.length ? (
              <p className="flex flex-wrap items-baseline gap-1.5 text-[12.5px]">
                {data.codeowners.owners.map((o) => (
                  <span key={o} className="rounded border border-accent/30 bg-accent/10 px-1.5 py-0.5 font-mono text-[11.5px] text-accent">
                    {o}
                  </span>
                ))}
                <span className="text-[11.5px] text-faint" title={`${data.codeowners.file}, line ${data.codeowners.line}`}>
                  from <code className="font-mono">{data.codeowners.pattern}</code>
                </span>
              </p>
            ) : (
              <p className="text-[12.5px] text-muted">No CODEOWNERS rule covers this file.</p>
            )
          ) : (
            <p className="text-[12.5px] text-faint">The repository has no CODEOWNERS file.</p>
          )}
          {data.authors.length > 0 ? (
            <ul className="mt-2.5 space-y-1">
              {data.authors.map((a) => (
                <li key={a.name} className="flex items-center gap-2 text-[12.5px]">
                  <UserRound size={12} className="shrink-0 text-faint" />
                  <span className="min-w-0 flex-1 truncate text-ink">{a.name}</span>
                  <span className="font-mono text-[11.5px] text-muted tabular-nums">
                    {a.commits} commit{a.commits === 1 ? "" : "s"}
                  </span>
                  <span className="w-24 text-right text-[11.5px] text-faint">{days(a.last)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-[12.5px] text-faint">No commits in the fetched history touch this file.</p>
          )}
        </>
      )}
    </Section>
  );
}

/** One line of evidence: the relationship, where it happens, and the source text. */
function EvidenceRow({ edge, path, onOpenCode }: { edge: EdgeRow; path: string; onOpenCode: OpenCode }) {
  return (
    <button
      onClick={() => onOpenCode(path, edge.line)}
      className="group flex w-full items-baseline gap-2 rounded-md px-1.5 py-1 text-left hover:bg-panel-2"
      title={`${edge.type} · ${edge.confidence} confidence — open ${path}:${edge.line}`}
    >
      <span className={clsx("h-1.5 w-1.5 shrink-0 translate-y-[-1px] rounded-full", CONFIDENCE[edge.confidence])} />
      <span className="w-14 shrink-0 text-[11px] text-muted">{edge.type}</span>
      <span className="w-9 shrink-0 text-right font-mono text-[11px] text-faint group-hover:text-accent">
        :{edge.line ?? "–"}
      </span>
      <code className="min-w-0 truncate font-mono text-[11.5px] text-ink/80">{edge.evidence}</code>
    </button>
  );
}

function EdgeGroups({
  edges,
  side,
  onSelectPath,
  onOpenCode,
  limit = 12,
}: {
  edges: EdgeRow[];
  side: "source" | "target";
  onSelectPath: (path: string) => void;
  onOpenCode: OpenCode;
  limit?: number;
}) {
  const [all, setAll] = useState(false);
  const groups = groupBy(edges, (e) => (side === "source" ? e.source_path : (e.target_path ?? "")));
  const shown = all ? groups : groups.slice(0, limit);
  if (!groups.length) return <p className="text-[13px] text-faint">None.</p>;
  return (
    <div className="space-y-2.5">
      {shown.map(([path, rows]) => (
        <div key={path}>
          <button
            onClick={() => onSelectPath(path)}
            className="block max-w-full truncate font-mono text-[12px] text-ink hover:text-accent"
            title={`Select ${path}`}
          >
            {path}
          </button>
          <div className="mt-0.5">
            {rows.slice(0, 4).map((e, i) => (
              <EvidenceRow key={i} edge={e} path={e.source_path} onOpenCode={onOpenCode} />
            ))}
            {rows.length > 4 && (
              <p className="pl-1.5 text-[11px] text-faint">+{rows.length - 4} more references</p>
            )}
          </div>
        </div>
      ))}
      {groups.length > limit && (
        <button onClick={() => setAll(!all)} className="text-[12px] text-accent hover:underline">
          {all ? "Show fewer" : `Show all ${groups.length} files`}
        </button>
      )}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-lg border border-line bg-panel-2/50 px-3 py-2">
      <p className="text-[11px] text-muted">{label}</p>
      <p className="mt-0.5 font-mono text-[15px] text-ink tabular-nums">{value}</p>
    </div>
  );
}

function Header({ title, subtitle, onClose, pills }: { title: string; subtitle?: ReactNode; onClose: () => void; pills?: ReactNode }) {
  return (
    <header className="px-4 pt-4 pb-3">
      <div className="flex items-start gap-2">
        <p className="min-w-0 flex-1 font-mono text-[13px] leading-snug break-all text-ink" data-testid="inspector-title">
          {title}
        </p>
        <button onClick={onClose} className="text-muted hover:text-ink" aria-label="Clear selection">
          <X size={15} />
        </button>
      </div>
      {subtitle && <p className="mt-1 text-[12px] text-muted">{subtitle}</p>}
      {pills && <div className="mt-2.5 flex flex-wrap gap-1.5">{pills}</div>}
    </header>
  );
}

export function FileInspector({
  repoId,
  path,
  hot,
  onClose,
  onSelectPath,
  onOpenCode,
}: {
  repoId: number;
  path: string;
  hot: boolean;
  onClose: () => void;
  onSelectPath: (path: string) => void;
  onOpenCode: OpenCode;
}) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["graph-file", repoId, path],
    queryFn: () => api.get<FileDetail>(`/api/repos/${repoId}/graph/file?path=${encodeURIComponent(path)}`),
  });
  if (isLoading) return <div className="m-4 h-40 animate-pulse rounded-lg bg-panel-2" />;
  if (isError || !data) return <p className="p-4 text-sm text-seed">Could not load {path}.</p>;
  const m = data.metrics;
  const symbols = data.symbols.filter((s) => s.kind !== "method" || s.used_by > 0);
  return (
    <div data-testid="file-inspector">
      <Header
        title={data.path}
        subtitle={`${data.language ?? "Unknown"} · ${data.loc.toLocaleString()} lines`}
        onClose={onClose}
        pills={
          <>
            {hot && <Pill tone="accent">Hot file</Pill>}
            {m.in_cycle && <Pill tone="warn">In an import cycle</Pill>}
            {data.parse_status === "failed" && <Pill tone="seed">Could not parse</Pill>}
            {data.parse_status === "partial" && (
              <Pill tone="warn">
                Partly parsed
              </Pill>
            )}
            {data.tested_by.length === 0 && !/(^|\/)tests?\//.test(path) && (
              <Pill tone="muted">No test imports it</Pill>
            )}
          </>
        }
      />
      <div className="grid grid-cols-2 gap-2 px-4 pb-3.5">
        <Metric label="Imported by" value={m.importers} />
        <Metric label="Imports" value={m.imports} />
        <Metric label="Symbols" value={data.symbols.length} />
        <Metric label="Centrality" value={(m.pagerank * 100).toFixed(2)} />
      </div>

      {data.cycle && (
        <Section title="Import cycle" count={data.cycle.length} testId="inspector-cycle">
          <p className="mb-2 text-[12px] leading-relaxed text-muted">
            These files import each other when Python loads them, so none can be loaded on its own.
          </p>
          <ol className="space-y-1">
            {data.cycle.map((p) => (
              <li key={p} className="flex items-center gap-2">
                <Repeat2 size={12} className="shrink-0 text-warn" />
                <button
                  onClick={() => onSelectPath(p)}
                  className={clsx("truncate font-mono text-[12px] hover:text-accent", p === path ? "text-warn" : "text-ink")}
                >
                  {p}
                </button>
              </li>
            ))}
          </ol>
        </Section>
      )}

      <Section title="Imported by" count={new Set(data.incoming.map((e) => e.source_path)).size} testId="inspector-incoming">
        <EdgeGroups edges={data.incoming} side="source" onSelectPath={onSelectPath} onOpenCode={onOpenCode} />
      </Section>

      <Section title="Imports" count={new Set(data.outgoing_internal.map((e) => e.target_path)).size}>
        <EdgeGroups edges={data.outgoing_internal} side="target" onSelectPath={onSelectPath} onOpenCode={onOpenCode} />
      </Section>

      {data.outgoing_external.length > 0 && (
        <Section title="External packages" count={data.outgoing_external.length}>
          <div className="flex flex-wrap gap-1.5">
            {data.outgoing_external.map((p) => (
              <span key={p} className="inline-flex items-center gap-1 rounded-md border border-line bg-panel-2 px-2 py-0.5 font-mono text-[11.5px] text-muted">
                <Package size={11} />
                {p}
              </span>
            ))}
          </div>
        </Section>
      )}

      <OwnershipSection repoId={repoId} path={data.path} />

      <Section title="Tested by" count={data.tested_by.length}>
        {data.tested_by.length ? (
          <ul className="space-y-1">
            {data.tested_by.map((t) => (
              <li key={t} className="flex items-center gap-2">
                <FlaskConical size={12} className="shrink-0 text-info" />
                <button onClick={() => onSelectPath(t)} className="truncate font-mono text-[12px] text-ink hover:text-accent">
                  {t}
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[13px] text-faint">No test file imports, calls or subclasses anything here.</p>
        )}
      </Section>

      <Section title="Symbols" count={symbols.length}>
        {symbols.length ? (
          <ul>
            {symbols.slice(0, 60).map((s) => (
              <li key={s.id}>
                <button
                  onClick={() => onOpenCode(path, s.start_line)}
                  className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-panel-2"
                  title={s.signature ?? s.qualified_name}
                >
                  {s.kind === "class" ? (
                    <Box size={12} className="shrink-0 text-info" />
                  ) : (
                    <Braces size={12} className="shrink-0 text-muted" />
                  )}
                  <span className={clsx("min-w-0 flex-1 truncate font-mono text-[12px]", s.is_public ? "text-ink" : "text-muted")}>
                    {s.kind === "method" ? s.qualified_name.split(".").slice(-2).join(".") : s.name}
                  </span>
                  {s.used_by > 0 && (
                    <span className="font-mono text-[11px] text-accent" title={`${s.used_by} references from other files`}>
                      ×{s.used_by}
                    </span>
                  )}
                  <span className="w-9 text-right font-mono text-[11px] text-faint">:{s.start_line}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-[13px] text-faint">No classes or functions.</p>
        )}
      </Section>
    </div>
  );
}

export function SymbolInspector({
  repoId,
  symbolId,
  onClose,
  onSelectSymbol,
  onOpenCode,
}: {
  repoId: number;
  symbolId: string;
  onClose: () => void;
  onSelectSymbol: (id: string) => void;
  onOpenCode: OpenCode;
}) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["symbol", repoId, symbolId],
    queryFn: () => api.get<SymbolDetail>(`/api/repos/${repoId}/symbols/${symbolId}`),
  });
  if (isLoading) return <div className="m-4 h-40 animate-pulse rounded-lg bg-panel-2" />;
  if (isError || !data) return <p className="p-4 text-sm text-seed">Could not load this symbol.</p>;
  const rows = (edges: EdgeRow[], pick: (e: EdgeRow) => { id?: number; name: string }) =>
    edges.length ? (
      <ul>
        {edges.slice(0, 40).map((e, i) => {
          const t = pick(e);
          return (
            <li key={i} className="flex items-center gap-2 py-0.5">
              <button
                onClick={() => t.id && onSelectSymbol(String(t.id))}
                className="min-w-0 flex-1 truncate text-left font-mono text-[12px] text-ink hover:text-accent"
              >
                {t.name}
              </button>
              <button
                onClick={() => onOpenCode(e.source_path, e.line)}
                className="font-mono text-[11px] text-faint hover:text-accent"
                title={e.evidence ?? ""}
              >
                {e.source_path.split("/").pop()}:{e.line}
              </button>
            </li>
          );
        })}
      </ul>
    ) : (
      <p className="text-[13px] text-faint">None found.</p>
    );
  return (
    <div data-testid="symbol-inspector">
      <Header
        title={data.qualified_name}
        subtitle={`${data.kind} · ${data.path}:${data.start_line}`}
        onClose={onClose}
      />
      {data.signature && (
        <button
          onClick={() => onOpenCode(data.path, data.start_line)}
          className="mx-4 mb-3 block w-[calc(100%-2rem)] truncate rounded-lg border border-line bg-panel-2/60 px-3 py-2 text-left font-mono text-[12px] text-ink/90 hover:border-accent/50"
        >
          {data.signature}
        </button>
      )}
      {data.docstring && <p className="px-4 pb-3 text-[12.5px] leading-relaxed text-muted">{data.docstring}</p>}
      <Section title="Used by" count={data.callers.length}>
        {rows(data.callers, (e) => ({ id: e.source_symbol.id, name: e.source_symbol.qualified_name }))}
      </Section>
      <Section title="Uses" count={data.callees.length}>
        {rows(data.callees, (e) => ({ id: e.target_symbol?.id, name: e.target_symbol?.qualified_name ?? "?" }))}
      </Section>
    </div>
  );
}

export function NothingSelected({ level, children }: { level: GraphLevel; children?: ReactNode }) {
  return (
    <div className="p-4">
      <EmptyState title="Nothing selected">
        Click a {level === "file" ? "file" : "symbol"} in the graph or pick a hot file to see what depends on
        it, what it depends on, and the exact line behind every edge.
      </EmptyState>
      {children && <div className="mt-4">{children}</div>}
    </div>
  );
}

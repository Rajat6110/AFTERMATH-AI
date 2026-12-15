"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useMemo, useState } from "react";
import { EmptyState } from "@/components/ui/primitives";
import { api } from "@/lib/api";

type Matrix = {
  root: string;
  depth: number;
  groups: { name: string; files: number }[];
  cells: { from: string; to: string; count: number; mutual: boolean }[];
};

const MAX_GROUPS = 40;

/**
 * A dependency structure matrix of folders. Row imports column. Groups are ordered so the most
 * depended-on folders come last: in a clean layering every mark sits right of the diagonal, and
 * marks on both sides of it (amber) are folders that depend on each other.
 */
export function DependencyMatrix({
  repoId,
  onPickFolder,
}: {
  repoId: number;
  onPickFolder?: (folder: string) => void;
}) {
  const [includeTests, setIncludeTests] = useState(false);
  const [depth, setDepth] = useState<number | null>(null); // null: the API chooses
  const [hover, setHover] = useState<{ from: string; to: string } | null>(null);
  const q = useQuery({
    queryKey: ["matrix", repoId, depth, includeTests],
    queryFn: () =>
      api.get<Matrix>(`/api/repos/${repoId}/matrix?include_tests=${includeTests}` + (depth ? `&depth=${depth}` : "")),
    placeholderData: (prev) => prev,
    enabled: repoId > 0,
  });
  const m = q.data;
  const { groups, cell, max, mutualPairs } = useMemo(() => {
    const groups = [...(m?.groups ?? [])]
      .sort((a, b) => b.files - a.files)
      .slice(0, MAX_GROUPS)
      .map((g) => g.name);
    const keep = new Set(groups);
    const ordered = (m?.groups ?? []).map((g) => g.name).filter((n) => keep.has(n));
    const cell = new Map<string, { count: number; mutual: boolean }>();
    let max = 1;
    let mutualPairs = 0;
    for (const c of m?.cells ?? []) {
      if (!keep.has(c.from) || !keep.has(c.to)) continue;
      cell.set(`${c.from}\u0000${c.to}`, c);
      max = Math.max(max, c.count);
      if (c.mutual && c.from < c.to) mutualPairs += 1;
    }
    return { groups: ordered, cell, max, mutualPairs };
  }, [m]);

  if (q.isLoading) return <div className="grid h-full place-items-center text-[13px] text-muted">Loading matrix…</div>;
  if (q.isError || !m) return <div className="grid h-full place-items-center text-sm text-seed">Could not load the matrix.</div>;
  if (groups.length < 2)
    return (
      <div className="grid h-full place-items-center p-8">
        <EmptyState title="One folder only" className="max-w-md">
          Every analysable file sits in one folder at this depth. Try a deeper level.
        </EmptyState>
      </div>
    );

  const hovered = hover ? cell.get(`${hover.from}\u0000${hover.to}`) : undefined;
  const size = groups.length > 24 ? 18 : groups.length > 12 ? 24 : 32;

  return (
    <div className="flex h-full flex-col" data-testid="dependency-matrix">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-3">
        <p className="min-w-0 flex-1 text-[12.5px] leading-relaxed text-muted">
          Each row is a folder{m.root && <> under <code className="font-mono text-ink">{m.root}/</code></>}; a mark
          means it imports the column&apos;s folder. Folders most depended on come last.{" "}
          {mutualPairs > 0 ? (
            <span className="text-warn">
              {mutualPairs} pair{mutualPairs === 1 ? "" : "s"} of folders depend on each other.
            </span>
          ) : (
            <span className="text-ok">No two folders depend on each other.</span>
          )}
        </p>
        <label className="flex cursor-pointer items-center gap-2 text-[12.5px] text-muted select-none">
          <input
            type="checkbox"
            checked={includeTests}
            onChange={(e) => setIncludeTests(e.target.checked)}
            className="accent-accent"
          />
          Tests
        </label>
        <label className="flex items-center gap-2 text-[12.5px] text-muted">
          Folder depth
          <select
            value={m.depth}
            onChange={(e) => setDepth(Number(e.target.value))}
            className="h-8 rounded-lg border border-line-strong bg-panel-2 px-2 text-[13px] text-ink"
          >
            {[1, 2, 3, 4].map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="min-h-0 flex-1 overflow-auto p-4">
        <table className="border-separate border-spacing-0 text-[12px]">
          <thead>
            <tr>
              <th />
              {groups.map((g, j) => (
                <th
                  key={g}
                  scope="col"
                  title={g}
                  style={{ width: size, minWidth: size }}
                  className={clsx(
                    "pb-1 text-center font-mono text-[10.5px] font-normal",
                    hover?.to === g ? "text-accent" : "text-faint",
                  )}
                >
                  {j + 1}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {groups.map((row, i) => (
              <tr key={row}>
                <th scope="row" className="max-w-[260px] pr-3 text-left font-normal">
                  <button
                    onClick={() => onPickFolder?.(m.root ? `${m.root}/${row}` : row)}
                    disabled={!onPickFolder || row === "(top level)"}
                    className={clsx(
                      "flex w-full items-baseline gap-2 truncate text-left disabled:cursor-default",
                      hover?.from === row ? "text-accent" : "text-ink enabled:hover:text-accent",
                    )}
                    title={`${row}: show these files on the graph`}
                  >
                    <span className="w-5 shrink-0 text-right font-mono text-[10.5px] text-faint">{i + 1}</span>
                    <span className="truncate font-mono">{row}</span>
                  </button>
                </th>
                {groups.map((col) => {
                  const c = cell.get(`${row}\u0000${col}`);
                  const diag = row === col;
                  const alpha = c ? 0.25 + 0.75 * Math.sqrt(c.count / max) : 0;
                  return (
                    <td
                      key={col}
                      onMouseEnter={() => setHover({ from: row, to: col })}
                      onMouseLeave={() => setHover(null)}
                      style={{
                        width: size,
                        minWidth: size,
                        height: size,
                        backgroundColor: c
                          ? `color-mix(in oklab, var(--color-${c.mutual ? "warn" : "accent"}) ${Math.round(alpha * 100)}%, transparent)`
                          : undefined,
                      }}
                      className={clsx(
                        "border border-line/60 text-center font-mono text-[10.5px] tabular-nums",
                        diag && "bg-panel-2",
                        c ? "text-bg" : "text-faint",
                      )}
                    >
                      {c && size >= 24 ? c.count : diag && size >= 24 ? "·" : ""}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="min-h-9 border-t border-line px-4 py-2 text-[12.5px] text-muted" aria-live="polite">
        {hover && hover.from !== hover.to ? (
          hovered ? (
            <>
              <span className="font-mono text-ink">{hover.from}</span> imports{" "}
              <span className="font-mono text-ink">{hover.to}</span>: {hovered.count} file-to-file link
              {hovered.count === 1 ? "" : "s"}
              {hovered.mutual && <span className="text-warn">, and is imported back</span>}.
            </>
          ) : (
            <>
              <span className="font-mono text-ink">{hover.from}</span> does not import{" "}
              <span className="font-mono text-ink">{hover.to}</span>.
            </>
          )
        ) : (
          "Point at a cell to see what it counts. Click a folder to see its files on the graph."
        )}
      </p>
    </div>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { EyeOff } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { AnalysisDetail, AnalysisDiff, ChangedSymbol, DiffFile, DiffHunk } from "@/lib/types";
import { CHANGE_LABEL, CHANGE_TONE, Delta, StatusLetter } from "./meta";

const MAX_LINES = 4000;

type Row =
  | { t: "hunk"; text: string }
  | { t: "line"; kind: " " | "-" | "+" | "\\"; text: string; old: number | null; new: number | null };

function rows(hunks: DiffHunk[]): Row[] {
  const out: Row[] = [];
  for (const h of hunks) {
    out.push({ t: "hunk", text: `@@ -${h.old_start},${h.old_len} +${h.new_start},${h.new_len} @@ ${h.section}`.trimEnd() });
    let o = h.old_start;
    let n = h.new_start;
    for (const raw of h.lines) {
      const kind = (raw[0] ?? " ") as " " | "-" | "+" | "\\";
      const text = raw.slice(1);
      if (kind === "-") out.push({ t: "line", kind, text, old: o++, new: null });
      else if (kind === "+") out.push({ t: "line", kind, text, old: null, new: n++ });
      else if (kind === "\\") out.push({ t: "line", kind, text: raw, old: null, new: null });
      else out.push({ t: "line", kind: " ", text, old: o++, new: n++ });
    }
  }
  return out;
}

type Side = Extract<Row, { t: "line" }> | null;

/** Pair removed and added runs side by side; context lines sit on both sides. */
function splitRows(all: Row[]): ({ t: "hunk"; text: string } | { t: "pair"; l: Side; r: Side })[] {
  const out: ({ t: "hunk"; text: string } | { t: "pair"; l: Side; r: Side })[] = [];
  let i = 0;
  while (i < all.length) {
    const row = all[i];
    if (row.t === "hunk") {
      out.push(row);
      i++;
    } else if (row.kind === "-" || row.kind === "+") {
      const dels: Side[] = [];
      const adds: Side[] = [];
      while (i < all.length && all[i].t === "line" && (all[i] as Side)!.kind === "-") dels.push(all[i++] as Side);
      while (i < all.length && all[i].t === "line" && (all[i] as Side)!.kind === "+") adds.push(all[i++] as Side);
      for (let k = 0; k < Math.max(dels.length, adds.length); k++) out.push({ t: "pair", l: dels[k] ?? null, r: adds[k] ?? null });
    } else {
      out.push({ t: "pair", l: row, r: row });
      i++;
    }
  }
  return out;
}

const BG = { "-": "bg-seed/[0.07]", "+": "bg-ok/[0.07]", " ": "", "\\": "" } as const;
const SIGN = { "-": "text-seed", "+": "text-ok", " ": "text-transparent", "\\": "text-faint" } as const;

/** Which changed symbol (if any) a new-side or old-side line belongs to: the gutter marker. */
function markerFor(symbols: ChangedSymbol[]) {
  return (line: Side) => {
    if (!line) return null;
    for (const s of symbols) {
      if (s.change_kind === "cosmetic" || !s.qualified_name) continue;
      if (line.new != null && s.new_start != null && s.new_end != null && line.new >= s.new_start && line.new <= s.new_end) return s;
      if (line.new == null && line.old != null && s.old_start != null && s.old_end != null && line.old >= s.old_start && line.old <= s.old_end)
        return s;
    }
    return null;
  };
}

const BAR = {
  "text-seed": "bg-seed",
  "text-blast": "bg-blast",
  "text-ok": "bg-ok",
  "text-faint": "bg-faint",
} as Record<string, string>;

function Gutter({ sym }: { sym: ChangedSymbol | null }) {
  return (
    <td className="w-[3px] p-0" title={sym ? `${sym.qualified_name}: ${CHANGE_LABEL[sym.change_kind].toLowerCase()}` : undefined}>
      {sym && <span className={clsx("block h-full min-h-[18px] w-[3px]", BAR[CHANGE_TONE[sym.change_kind]])} />}
    </td>
  );
}

function Num({ n }: { n: number | null }) {
  return <td className="w-10 pr-2 text-right align-top font-mono text-[11px] text-faint select-none tabular-nums">{n ?? ""}</td>;
}

function Code({ line }: { line: Side }) {
  if (!line) return <td className="bg-panel-2/40" colSpan={2} />;
  return (
    <>
      <td className={clsx("w-4 text-center align-top font-mono text-[12px] select-none", SIGN[line.kind], BG[line.kind])}>
        {line.kind === "\\" ? "" : line.kind}
      </td>
      <td className={clsx("pr-4 font-mono text-[12px] leading-[18px] whitespace-pre text-ink/90", BG[line.kind], line.kind === "\\" && "text-faint italic")}>
        {line.text || " "}
      </td>
    </>
  );
}

function FileBody({ file, symbols, mode, focusLine }: { file: DiffFile; symbols: ChangedSymbol[]; mode: "unified" | "split"; focusLine: number | null }) {
  const ref = useRef<HTMLDivElement>(null);
  const all = useMemo(() => rows(file.hunks), [file.hunks]);
  const marker = useMemo(() => markerFor(symbols), [symbols]);
  const capped = all.length > MAX_LINES;
  const shown = capped ? all.slice(0, MAX_LINES) : all;

  useEffect(() => {
    if (!focusLine) return;
    const el = ref.current?.querySelector(`[data-new="${focusLine}"]`) ?? ref.current?.querySelector(`[data-old="${focusLine}"]`);
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focusLine, file.path]);

  if (file.hidden)
    return (
      <p className="flex items-center gap-2 px-4 py-6 text-[13px] text-muted">
        <EyeOff size={15} className="text-warn" /> Contents withheld: this {file.hidden}.
      </p>
    );
  if (file.binary) return <p className="px-4 py-6 text-[13px] text-muted">Binary file; no text diff.</p>;
  if (!file.hunks.length)
    return <p className="px-4 py-6 text-[13px] text-muted">{file.status === "renamed" ? "Renamed without content changes." : "No content changes."}</p>;

  return (
    <div ref={ref} className="overflow-x-auto">
      <table className="w-full border-collapse">
        <tbody>
          {mode === "unified"
            ? shown.map((r, i) =>
                r.t === "hunk" ? (
                  <tr key={i}>
                    <td colSpan={5} className="border-y border-line bg-info/[0.06] px-3 py-1 font-mono text-[11.5px] text-info/90">
                      {r.text}
                    </td>
                  </tr>
                ) : (
                  <tr key={i} data-new={r.new ?? undefined} data-old={r.new == null ? (r.old ?? undefined) : undefined} className={clsx(focusLine && r.new === focusLine && "outline outline-1 outline-accent/50")}>
                    <Gutter sym={marker(r)} />
                    <Num n={r.old} />
                    <Num n={r.new} />
                    <Code line={r} />
                  </tr>
                ),
              )
            : splitRows(shown).map((r, i) =>
                r.t === "hunk" ? (
                  <tr key={i}>
                    <td colSpan={7} className="border-y border-line bg-info/[0.06] px-3 py-1 font-mono text-[11.5px] text-info/90">
                      {r.text}
                    </td>
                  </tr>
                ) : (
                  <tr key={i} data-new={r.r?.new ?? undefined} data-old={r.l?.old ?? undefined}>
                    <Num n={r.l?.old ?? null} />
                    <Code line={r.l} />
                    <Gutter sym={marker(r.r ?? r.l)} />
                    <Num n={r.r?.new ?? null} />
                    <Code line={r.r} />
                  </tr>
                ),
              )}
        </tbody>
      </table>
      {capped && <p className="border-t border-line px-4 py-2 text-[12px] text-faint">Showing the first {MAX_LINES.toLocaleString()} lines of this file&apos;s diff.</p>}
    </div>
  );
}

export function DiffView({
  a,
  selected,
  onSelect,
  focusLine,
}: {
  a: AnalysisDetail;
  selected: string | null;
  onSelect: (path: string) => void;
  focusLine: number | null;
}) {
  const [mode, setMode] = useState<"unified" | "split">("unified");
  const diff = useQuery({
    queryKey: ["analysis-diff", a.id],
    queryFn: () => api.get<AnalysisDiff>(`/api/analyses/${a.id}/diff`),
    staleTime: Infinity,
  });
  const byPath = useMemo(() => new Map((diff.data?.files ?? []).map((f) => [f.path, f])), [diff.data]);
  const current = selected ?? a.files.find((f) => f.analysed)?.path ?? a.files[0]?.path ?? null;
  const file = current ? byPath.get(current) : undefined;
  const meta = a.files.find((f) => f.path === current);
  const symbols = useMemo(() => a.changed_symbols.filter((s) => s.path === current), [a.changed_symbols, current]);
  const changedPaths = useMemo(() => new Set(a.changed_symbols.filter((s) => s.change_kind !== "cosmetic").map((s) => s.path)), [a.changed_symbols]);

  return (
    <section className="overflow-hidden rounded-xl border border-line bg-panel" aria-label="Diff">
      <header className="flex items-center gap-3 border-b border-line px-4 py-3">
        <h2 className="text-[15px] font-semibold text-ink">Diff</h2>
        <span className="text-[12px] text-muted">
          {a.files_changed} {a.files_changed === 1 ? "file" : "files"} · <Delta add={a.additions} del={a.deletions} />
        </span>
        <div className="ml-auto flex rounded-lg border border-line-strong bg-panel-2 p-0.5" role="tablist" aria-label="Diff layout">
          {(["unified", "split"] as const).map((m) => (
            <button
              key={m}
              role="tab"
              aria-selected={mode === m}
              onClick={() => setMode(m)}
              className={clsx("h-6 rounded-md px-2.5 text-[12px] font-medium capitalize", mode === m ? "bg-accent text-bg" : "text-muted hover:text-ink")}
            >
              {m}
            </button>
          ))}
        </div>
      </header>
      <div className="grid md:grid-cols-[240px_minmax(0,1fr)]">
        <nav className="max-h-[560px] overflow-y-auto border-b border-line py-1 md:border-r md:border-b-0" aria-label="Changed files">
          {a.files.map((f) => (
            <button
              key={f.path}
              onClick={() => onSelect(f.path)}
              aria-current={f.path === current}
              title={f.note ?? f.path}
              className={clsx(
                "flex w-full items-center gap-2 px-3 py-1.5 text-left",
                f.path === current ? "bg-accent/10" : "hover:bg-panel-2",
              )}
            >
              <StatusLetter status={f.status} />
              <span className={clsx("min-w-0 flex-1 truncate font-mono text-[12px]", f.analysed ? "text-ink" : "text-muted")} dir="rtl">
                {f.path}
              </span>
              {changedPaths.has(f.path) && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-seed" title="Changes code other files use" />}
              {f.note?.includes("secret") && <EyeOff size={12} className="shrink-0 text-warn" aria-label="Contents withheld" />}
            </button>
          ))}
        </nav>
        <div className="min-w-0">
          {current && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-4 py-2">
              <span className="font-mono text-[12.5px] text-ink">
                {meta?.old_path && meta.old_path !== current && <span className="text-muted">{meta.old_path} → </span>}
                {current}
              </span>
              {meta && <Delta add={meta.additions} del={meta.deletions} />}
              {meta?.note && !meta.note.includes("secret") && <span className="text-[11.5px] text-faint">{meta.note}</span>}
              {symbols.filter((s) => s.qualified_name).length > 0 && (
                <span className="flex flex-wrap gap-x-3 text-[11.5px]">
                  {symbols
                    .filter((s) => s.qualified_name)
                    .slice(0, 8)
                    .map((s) => (
                      <span key={s.id} className={CHANGE_TONE[s.change_kind]}>
                        {s.qualified_name}
                      </span>
                    ))}
                </span>
              )}
            </div>
          )}
          <div className="max-h-[560px] overflow-y-auto">
            {diff.isLoading ? (
              <p className="px-4 py-6 text-[13px] text-muted">Loading diff…</p>
            ) : diff.data?.truncated && !file ? (
              <p className="px-4 py-6 text-[13px] text-muted">This diff was too large to keep in full; the analysis above still covers every file.</p>
            ) : file ? (
              <FileBody file={file} symbols={symbols} mode={mode} focusLine={focusLine} />
            ) : (
              <p className="px-4 py-6 text-[13px] text-muted">No diff for this file.</p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

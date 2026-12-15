"use client";

import clsx from "clsx";
import type { ChangedSymbol } from "@/lib/types";
import { CHANGE_LABEL, CHANGE_TONE } from "./meta";

const ORDER = ["removed", "renamed", "signature_changed", "moved", "body_changed", "added", "cosmetic"];

/** What changed, symbol by symbol, breaking kinds first. Clicking a row jumps to it in the diff. */
export function ChangedSymbols({ symbols, onJump }: { symbols: ChangedSymbol[]; onJump: (path: string, line: number | null) => void }) {
  const named = symbols
    .filter((s) => s.qualified_name || s.change_kind !== "cosmetic")
    .sort((a, b) => ORDER.indexOf(a.change_kind) - ORDER.indexOf(b.change_kind) || b.dependants - a.dependants);
  const cosmetic = symbols.filter((s) => s.change_kind === "cosmetic").length;
  return (
    <section className="rounded-xl border border-line bg-panel" aria-label="Changed symbols">
      <header className="flex items-baseline justify-between border-b border-line px-5 py-3">
        <h2 className="text-[15px] font-semibold text-ink">Changed code</h2>
        <span className="text-[12px] text-faint">
          {symbols.length - cosmetic} that matter{cosmetic ? ` · ${cosmetic} cosmetic` : ""}
        </span>
      </header>
      {named.length === 0 ? (
        <p className="px-5 py-4 text-[13px] text-muted">No Python function, class or module-level code changed.</p>
      ) : (
        <ul className="max-h-80 divide-y divide-line/60 overflow-y-auto" data-testid="changed-symbols">
          {named.map((s) => (
            <li key={s.id}>
              <button
                onClick={() => onJump(s.path, s.new_start ?? s.old_start)}
                className="grid w-full grid-cols-[128px_minmax(0,1fr)_auto] items-baseline gap-3 px-5 py-2 text-left hover:bg-panel-2"
              >
                <span className={clsx("text-[12px] font-medium", CHANGE_TONE[s.change_kind])}>{CHANGE_LABEL[s.change_kind]}</span>
                <span className="min-w-0">
                  <span className="block truncate font-mono text-[12.5px] text-ink">
                    {s.qualified_name || <span className="text-muted">module-level code</span>}
                    {s.kind !== "module" && s.qualified_name && <span className="ml-2 font-sans text-[11px] text-faint">{s.kind}</span>}
                  </span>
                  <span className="block truncate font-mono text-[11px] text-faint">
                    {s.change_kind === "moved" && s.old_path ? `${s.old_path} → ` : ""}
                    {s.path}
                    {(s.new_start ?? s.old_start) ? `:${s.new_start ?? s.old_start}` : ""}
                  </span>
                  {s.change_kind === "renamed" && s.old_name && (
                    <span className="block truncate font-mono text-[11px] text-muted">was {s.old_name}</span>
                  )}
                  {s.change_kind === "signature_changed" && (
                    <span className="mt-0.5 block font-mono text-[11px] leading-relaxed">
                      <span className="block truncate text-seed/80 line-through decoration-seed/40">{s.old_signature}</span>
                      <span className="block truncate text-ok/90">{s.new_signature}</span>
                    </span>
                  )}
                </span>
                <span className="text-right text-[11.5px] text-muted" title="Places in other code that use it">
                  {s.dependants > 0 ? (
                    <>
                      used by <span className="font-mono text-ink">{s.dependants}</span>
                    </>
                  ) : (
                    <span className="text-faint">unused</span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

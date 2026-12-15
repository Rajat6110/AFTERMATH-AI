"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { api } from "@/lib/api";
import { SideTag } from "./meta";

export type SourceTarget = { path: string; side: "base" | "head"; line?: number | null };

/** A file on one side of a change, with the cited line highlighted. */
export function SourceDrawer({ analysisId, target, onClose }: { analysisId: number; target: SourceTarget; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const q = useQuery({
    queryKey: ["side-source", analysisId, target.path, target.side],
    queryFn: () =>
      api.get<{ content: string; truncated: boolean }>(
        `/api/analyses/${analysisId}/source?path=${encodeURIComponent(target.path)}&side=${target.side}`,
      ),
    staleTime: Infinity,
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    if (!q.data || !target.line) return;
    ref.current?.querySelector(`[data-line="${target.line}"]`)?.scrollIntoView({ block: "center" });
  }, [q.data, target.line]);

  const lines = q.data?.content.split("\n") ?? [];
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50 print:hidden" onClick={onClose}>
      <div
        className="flex h-full w-full max-w-3xl flex-col p-3"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-label={`Source of ${target.path}`}
      >
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-line-strong bg-panel">
          <header className="flex items-center gap-3 border-b border-line px-4 py-3">
            <span className="min-w-0 flex-1 truncate font-mono text-[13px] text-ink">
              {target.path}
              {target.line ? `:${target.line}` : ""}
            </span>
            <SideTag side={target.side} />
            <button onClick={onClose} aria-label="Close" className="text-muted hover:text-ink">
              <X size={16} />
            </button>
          </header>
          <div ref={ref} className="min-h-0 flex-1 overflow-auto py-2">
            {q.isLoading && <p className="px-4 text-[13px] text-muted">Loading…</p>}
            {q.isError && <p className="px-4 text-[13px] text-seed">{(q.error as Error).message}</p>}
            <table className="w-full border-collapse">
              <tbody>
                {lines.map((text, i) => (
                  <tr key={i} data-line={i + 1} className={clsx(target.line === i + 1 && "bg-accent/10")}>
                    <td className="w-12 pr-3 text-right align-top font-mono text-[11px] text-faint select-none">{i + 1}</td>
                    <td className="pr-4 font-mono text-[12px] leading-[19px] whitespace-pre text-ink/90">{text || " "}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}

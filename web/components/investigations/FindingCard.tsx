"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, X } from "lucide-react";
import { api } from "@/lib/api";
import type { InvestigationFinding } from "@/lib/types";
import { SeverityChip, SideTag } from "./meta";
import type { SourceTarget } from "./SourceDrawer";

export function FindingCard({
  f,
  investigationId,
  onOpen,
}: {
  f: InvestigationFinding;
  investigationId: number;
  onOpen: (t: SourceTarget) => void;
}) {
  const qc = useQueryClient();
  const verdict = useMutation({
    mutationFn: (v: "confirmed" | "rejected" | null) =>
      api.post(`/api/investigation-findings/${f.id}/verdict`, { verdict: v }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["investigation", investigationId] }),
  });
  const set = (v: "confirmed" | "rejected") => verdict.mutate(f.human_verdict === v ? null : v);

  return (
    <li className="border-b border-line/70 py-4 last:border-0 print:break-inside-avoid" data-testid="ai-finding">
      <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
        <SeverityChip severity={f.severity} />
        <h3 className="min-w-0 flex-1 text-[14.5px] leading-snug font-medium text-ink">{f.title}</h3>
        <div className="flex items-center gap-1 print:hidden" role="group" aria-label="Your verdict">
          <button
            onClick={() => set("confirmed")}
            aria-pressed={f.human_verdict === "confirmed"}
            title="This finding is right"
            className={clsx(
              "flex h-7 items-center gap-1 rounded-md border px-2 text-[12px]",
              f.human_verdict === "confirmed" ? "border-ok/50 bg-ok/10 text-ok" : "border-line-strong text-muted hover:text-ink",
            )}
          >
            <Check size={13} /> Right
          </button>
          <button
            onClick={() => set("rejected")}
            aria-pressed={f.human_verdict === "rejected"}
            title="This finding is wrong"
            className={clsx(
              "flex h-7 items-center gap-1 rounded-md border px-2 text-[12px]",
              f.human_verdict === "rejected" ? "border-seed/50 bg-seed/10 text-seed" : "border-line-strong text-muted hover:text-ink",
            )}
          >
            <X size={13} /> Wrong
          </button>
        </div>
      </div>
      <button
        onClick={() => onOpen({ path: f.path, side: "head", line: f.line })}
        className="mt-1 font-mono text-[12px] text-accent hover:underline"
      >
        {f.path}
        {f.line ? `:${f.line}` : ""}
      </button>
      <p className="mt-2 max-w-[75ch] text-[13.5px] leading-relaxed text-muted">{f.explanation}</p>
      <ul className="mt-3 space-y-1.5" aria-label="Evidence">
        {f.evidence.map((e, i) => (
          <li key={i}>
            <button
              onClick={() => onOpen({ path: e.path, side: e.side, line: e.line })}
              className="group flex w-full items-baseline gap-2 rounded-md border border-line bg-bg px-2.5 py-1.5 text-left hover:border-accent/40"
              title="Open the code at this line"
            >
              <SideTag side={e.side} />
              <span className="shrink-0 font-mono text-[11.5px] text-muted group-hover:text-accent">
                {e.path}:{e.line}
              </span>
              <code className="min-w-0 truncate font-mono text-[11.5px] text-ink/85">{e.quote}</code>
            </button>
          </li>
        ))}
      </ul>
    </li>
  );
}

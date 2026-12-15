"use client";

import clsx from "clsx";
import Link from "next/link";
import { Spinner } from "@/components/ui/primitives";
import { timeAgo } from "@/lib/format";
import type { AnalysisBrief } from "@/lib/types";
import { analysisKindLabel, analysisTitle, Delta, refLine, RiskChip } from "./meta";

export function AnalysisRow({ a, showRepo = true }: { a: AnalysisBrief; showRepo?: boolean }) {
  const s = a.summary ?? {};
  const active = a.status === "queued" || a.status === "running";
  return (
    <Link
      href={`/changes/${a.id}`}
      className="grid grid-cols-[88px_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-panel-2"
      data-testid="analysis-row"
    >
      <span>
        {active ? (
          <span className="inline-flex items-center gap-1.5 text-[12px] text-accent">
            <Spinner /> {a.stage}
          </span>
        ) : a.status === "failed" ? (
          <span className="text-[12px] font-medium text-seed">failed</span>
        ) : (
          <RiskChip level={a.risk_level} />
        )}
      </span>
      <span className="min-w-0">
        <span className="block truncate text-[14px] text-ink">{analysisTitle(a)}</span>
        <span className="mt-0.5 block truncate font-mono text-[11.5px] text-faint">
          {showRepo && a.repository_name && <span className="text-muted">{a.repository_name} · </span>}
          {analysisKindLabel(a)} · {refLine(a)}
        </span>
      </span>
      <span className="text-right">
        <span className="block text-[12px] text-muted">
          {a.status === "done" ? (
            <>
              <span className={clsx("font-mono tabular-nums", (s.affected_files ?? 0) > 0 ? "text-blast" : "text-faint")}>
                {s.affected_files ?? 0}
              </span>{" "}
              affected · {a.files_changed} changed
            </>
          ) : (
            "—"
          )}
        </span>
        <span className="mt-0.5 block text-[11.5px] text-faint">
          <Delta add={a.additions} del={a.deletions} className="text-[11.5px]" /> · {timeAgo(a.created_at)}
        </span>
      </span>
    </Link>
  );
}

export function AnalysisList({ items, showRepo = true }: { items: AnalysisBrief[]; showRepo?: boolean }) {
  return (
    <div className="divide-y divide-line/70">
      {items.map((a) => (
        <AnalysisRow key={a.id} a={a} showRepo={showRepo} />
      ))}
    </div>
  );
}

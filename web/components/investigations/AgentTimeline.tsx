"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, ChevronRight, Minus, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { AgentName, InvestigationEvent, RunStatus } from "@/lib/types";
import { AGENTS, money, seconds, tokens } from "./meta";

type AgentState = {
  status: "pending" | "running" | "done" | "skipped" | "failed";
  reason?: string;
  calls: InvestigationEvent[];
  notes: string[];
  findings: number;
  rejected: number;
  done?: Record<string, unknown>;
  tokensIn: number;
  tokensOut: number;
  cost: number;
};

function argSummary(input: Record<string, unknown>): string {
  if (typeof input.path === "string") {
    const range = input.start_line ? `:${input.start_line}-${input.end_line}` : input.line ? `:${input.line}` : "";
    return `${input.path}${range}${input.side ? ` (${input.side === "head" ? "after" : "before"})` : ""}`;
  }
  const first = Object.values(input).find((v) => typeof v === "string");
  return typeof first === "string" ? first : "";
}

function fold(events: InvestigationEvent[]): Record<AgentName, AgentState> {
  const s = {} as Record<AgentName, AgentState>;
  for (const a of AGENTS) {
    s[a.name] = { status: "pending", calls: [], notes: [], findings: 0, rejected: 0, tokensIn: 0, tokensOut: 0, cost: 0 };
  }
  for (const e of events) {
    if (!e.agent || !s[e.agent]) continue;
    const a = s[e.agent];
    const d = e.data as Record<string, never>;
    if (e.type === "agent_started") a.status = "running";
    else if (e.type === "agent_done") Object.assign(a, { status: "done", done: d });
    else if (e.type === "agent_skipped") Object.assign(a, { status: "skipped", reason: d.reason });
    else if (e.type === "agent_failed") Object.assign(a, { status: "failed", reason: d.error });
    else if (e.type === "tool_call") a.calls.push(e);
    else if (e.type === "progress") a.notes.push(String(d.text));
    else if (e.type === "finding") a.findings++;
    else if (e.type === "claim_rejected") a.rejected++;
    else if (e.type === "usage") {
      a.tokensIn += (d.input_tokens ?? 0) + (d.cache_read_tokens ?? 0);
      a.tokensOut += d.output_tokens ?? 0;
      a.cost += d.cost_usd ?? 0;
    }
  }
  return s;
}

function Node({ status }: { status: AgentState["status"] }) {
  if (status === "running")
    return <span className="block h-4 w-4 animate-spin rounded-full border-2 border-accent border-r-transparent" aria-label="Running" />;
  if (status === "done")
    return (
      <span className="grid h-4 w-4 place-items-center rounded-full bg-accent text-bg" aria-label="Done">
        <Check size={11} strokeWidth={3} />
      </span>
    );
  if (status === "failed")
    return (
      <span className="grid h-4 w-4 place-items-center rounded-full bg-seed text-bg" aria-label="Failed">
        <X size={11} strokeWidth={3} />
      </span>
    );
  if (status === "skipped")
    return (
      <span className="grid h-4 w-4 place-items-center rounded-full border border-dashed border-faint text-faint" aria-label="Skipped">
        <Minus size={9} />
      </span>
    );
  return <span className="block h-4 w-4 rounded-full border-2 border-line-strong bg-bg" aria-label="Waiting" />;
}

/** The left column of an investigation: each agent, live, with every tool call it made. */
export function AgentTimeline({ investigationId, status }: { investigationId: number; status: RunStatus }) {
  const qc = useQueryClient();
  const active = status === "queued" || status === "running";
  const stored = useQuery({
    queryKey: ["investigation-events", investigationId],
    queryFn: () => api.get<InvestigationEvent[]>(`/api/investigations/${investigationId}/events`),
    staleTime: active ? 0 : Infinity,
  });
  const [live, setLive] = useState<InvestigationEvent[]>([]);
  const [open, setOpen] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!active || stored.isLoading) return;
    const after = stored.data?.at(-1)?.seq ?? 0;
    const es = new EventSource(`/api/investigations/${investigationId}/stream?after=${after}`);
    es.addEventListener("step", (m) => {
      const e = JSON.parse((m as MessageEvent).data) as InvestigationEvent;
      setLive((prev) => (prev.some((p) => p.seq === e.seq) ? prev : [...prev, e]));
      if (e.type === "agent_done" || e.type === "finding" || e.type === "done") {
        qc.invalidateQueries({ queryKey: ["investigation", investigationId] });
      }
    });
    es.addEventListener("end", () => {
      es.close();
      qc.invalidateQueries({ queryKey: ["investigation", investigationId] });
    });
    return () => es.close();
  }, [active, investigationId, stored.isLoading, stored.data, qc]);

  const events = useMemo(() => {
    const seen = new Set<number>();
    return [...(stored.data ?? []), ...live].filter((e) => !seen.has(e.seq) && seen.add(e.seq)).sort((a, b) => a.seq - b.seq);
  }, [stored.data, live]);
  const state = useMemo(() => fold(events), [events]);
  const error = events.find((e) => e.type === "error");

  return (
    <section className="rounded-xl border border-line bg-panel p-5 print:hidden" aria-label="Agent steps">
      <h2 className="text-[15px] font-semibold text-ink">Agent steps</h2>
      <ol className="relative mt-4" data-testid="agent-timeline">
        <span className="absolute top-2 bottom-2 left-[7px] w-px bg-line-strong" aria-hidden />
        {AGENTS.map(({ name, label }) => {
          const a = state[name];
          const expanded = open[name] ?? a.status === "running";
          const hasDetail = a.calls.length > 0 || a.notes.length > 0;
          return (
            <li key={name} className="relative pb-5 pl-7 last:pb-0" data-agent={name} data-status={a.status}>
              <span className="absolute top-0.5 left-0">
                <Node status={a.status} />
              </span>
              <button
                onClick={() => hasDetail && setOpen({ ...open, [name]: !expanded })}
                aria-expanded={hasDetail ? expanded : undefined}
                className={clsx("flex w-full items-baseline gap-2 text-left", !hasDetail && "cursor-default")}
              >
                <span className={clsx("text-[13.5px] font-medium", a.status === "pending" ? "text-faint" : "text-ink")}>{label}</span>
                {hasDetail && <ChevronRight size={12} className={clsx("text-faint transition-transform", expanded && "rotate-90")} />}
                <span className="ml-auto font-mono text-[11px] text-faint tabular-nums">
                  {a.status === "done" && a.done ? seconds(a.done.duration_ms as number) : a.status === "running" ? "working" : ""}
                </span>
              </button>
              {a.status === "done" && (
                <p className="mt-0.5 font-mono text-[11px] text-faint">
                  {a.calls.length} tool call{a.calls.length === 1 ? "" : "s"} · {tokens(a.tokensIn)} in · {tokens(a.tokensOut)} out ·{" "}
                  {money(a.cost)}
                  {a.findings + a.rejected > 0 && ` · ${a.findings} kept, ${a.rejected} rejected`}
                </p>
              )}
              {(a.status === "skipped" || a.status === "failed") && a.reason && (
                <p className={clsx("mt-0.5 text-[12px]", a.status === "failed" ? "text-seed" : "text-faint")}>{a.reason}</p>
              )}
              {expanded && hasDetail && (
                <ul className="mt-2 space-y-1">
                  {a.notes.slice(-2).map((n, i) => (
                    <li key={`n${i}`} className="text-[12px] leading-snug text-muted italic">
                      {n}
                    </li>
                  ))}
                  {a.calls.map((c) => {
                    const d = c.data as { tool: string; input: Record<string, unknown>; ok: boolean; ms: number; preview: string };
                    return (
                      <li key={c.seq} className="flex items-baseline gap-2 font-mono text-[11.5px]" title={d.preview}>
                        <span className={clsx("h-1.5 w-1.5 shrink-0 rounded-full", d.ok ? "bg-accent/70" : "bg-seed")} />
                        <span className="text-ink/85">{d.tool}</span>
                        <span className="min-w-0 truncate text-faint">{argSummary(d.input)}</span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </li>
          );
        })}
      </ol>
      {error && <p className="mt-4 rounded-md border border-seed/30 bg-seed/5 px-3 py-2 text-[12.5px] text-seed">{String((error.data as { message: string }).message)}</p>}
    </section>
  );
}

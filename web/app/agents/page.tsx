"use client";

import { useQuery } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { AiSetupNote } from "@/components/investigations/AiSetupNote";
import { money, seconds, tokens } from "@/components/investigations/meta";
import { PageHeader, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import type { AgentsOverview } from "@/lib/types";

const LABEL: Record<string, string> = {
  repository_analysis: "Repository analysis",
  dependency_mapping: "Dependency mapping",
  impact_assessment: "Impact assessment",
  test_generation: "Test generation",
  review: "Review",
};

export default function AgentsPage() {
  const q = useQuery({ queryKey: ["agents"], queryFn: () => api.get<AgentsOverview>("/api/agents") });
  const d = q.data;
  const hr = d?.human_review;

  return (
    <>
      <PageHeader
        section="System"
        title="Agents"
        icon={<Bot size={26} />}
        description="The five agents behind an investigation, in the order they run. They only have read-only tools that return code with its file and line."
      />
      {d && !d.configured && <AiSetupNote />}
      {d && (
        <div className="mt-5 grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
          <ol className="space-y-3">
            {d.agents.map((a, i) => (
              <li key={a.name} className="rounded-xl border border-line bg-panel p-5" data-testid="agent-card">
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <span className="font-mono text-[12px] text-faint">{i + 1}</span>
                  <h2 className="text-[15px] font-semibold text-ink">{LABEL[a.name]}</h2>
                  <span className="text-[12px] text-muted">effort {a.effort}</span>
                  <span className="ml-auto text-[12px] text-muted">
                    {a.runs} run{a.runs === 1 ? "" : "s"}
                    {a.skipped > 0 && ` · ${a.skipped} skipped`}
                    {a.failed > 0 && <span className="text-seed"> · {a.failed} failed</span>}
                  </span>
                </div>
                <p className="mt-2 max-w-[75ch] text-[13.5px] leading-relaxed text-muted">{a.description}</p>
                <p className="mt-3 flex flex-wrap gap-1.5">
                  {a.tools.map((t) => (
                    <code key={t} className="rounded border border-line bg-bg px-1.5 py-0.5 font-mono text-[11px] text-ink/80">
                      {t}
                    </code>
                  ))}
                </p>
                {a.runs > 0 && (
                  <p className="mt-3 font-mono text-[11.5px] text-faint">
                    average {seconds(a.avg_duration_ms)} · {a.avg_tool_calls} tool calls · {money(a.avg_cost_usd)} · {tokens(a.tokens)}{" "}
                    tokens in total
                  </p>
                )}
              </li>
            ))}
          </ol>
          <aside className="space-y-4">
            <section className="rounded-xl border border-line bg-panel p-5">
              <h2 className="text-[15px] font-semibold text-ink">Configuration</h2>
              <StatRow label="Default provider" value={d.provider ?? "none configured"} />
              <StatRow label="Default model" value={d.model ?? "chosen per investigation"} />
              <StatRow label="Token budget per investigation" value={tokens(d.budget_tokens)} />
              <StatRow label="Finished investigations" value={d.investigations.done} />
              <StatRow label="Average time" value={seconds(d.investigations.avg_duration_ms)} />
              <StatRow label="Spent in total" value={money(d.investigations.cost_usd)} />
            </section>
            <section className="rounded-xl border border-line bg-panel p-5" data-testid="human-review">
              <h2 className="text-[15px] font-semibold text-ink">Human review</h2>
              <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
                Findings people marked right or wrong. The share marked wrong is the agents&apos; measured mistake rate.
              </p>
              <StatRow label="Reviewed findings" value={hr?.reviewed ?? 0} />
              <StatRow label="Marked right" value={hr?.confirmed ?? 0} />
              <StatRow label="Marked wrong" value={hr?.rejected ?? 0} />
              <StatRow
                label="Mistake rate"
                value={hr?.rejected_rate == null ? "—" : `${(hr.rejected_rate * 100).toFixed(1)}%`}
              />
            </section>
          </aside>
        </div>
      )}
    </>
  );
}

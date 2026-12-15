"use client";

import { Sparkles } from "lucide-react";
import Link from "next/link";
import { RiskChip } from "@/components/changes/meta";
import { AiSetupNote } from "@/components/investigations/AiSetupNote";
import { money, seconds } from "@/components/investigations/meta";
import { Button, EmptyState, PageHeader, Spinner } from "@/components/ui/primitives";
import { timeAgo } from "@/lib/format";
import { useAiStatus, useInvestigations } from "@/lib/hooks";

export default function InvestigationsPage() {
  const ai = useAiStatus();
  const list = useInvestigations({ limit: 100 });

  return (
    <>
      <PageHeader
        section="AI"
        title="Investigations"
        icon={<Sparkles size={26} />}
        description="Five agents read a change analysis, check every link it found, and write a report in which every claim cites code that was verified to exist."
      />
      {ai.data && !ai.data.configured && <AiSetupNote />}
      <div className="mt-5">
        {list.isLoading ? (
          <div className="h-40 animate-pulse rounded-xl bg-panel" />
        ) : !list.data?.length ? (
          <EmptyState
            title="No investigations yet"
            action={
              <Link href="/changes">
                <Button variant="primary">Pick a change</Button>
              </Link>
            }
          >
            Open a change analysis and choose Investigate with AI. The agents read the diff, the code around it and the
            dependency graph; the report lists what the change can break, with evidence, and proposes tests.
          </EmptyState>
        ) : (
          <section className="divide-y divide-line/70 rounded-xl border border-line bg-panel" aria-label="Investigations">
            {list.data.map((i) => {
              const active = i.status === "queued" || i.status === "running";
              return (
                <Link
                  key={i.id}
                  href={`/investigations/${i.id}`}
                  className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-5 py-3.5 hover:bg-panel-2"
                  data-testid="investigation-row"
                >
                  <span className="min-w-0">
                    <span className="block truncate text-[14px] text-ink">
                      {i.status === "failed" ? <span className="text-seed">Stopped: {i.error}</span> : (i.headline ?? i.analysis_title)}
                    </span>
                    <span className="mt-0.5 block truncate text-[12px] text-faint">
                      {i.repository_name} · {i.analysis_title} · investigation {i.id}
                    </span>
                  </span>
                  <span className="text-right text-[12px] text-muted">
                    {active ? (
                      <span className="inline-flex items-center gap-1.5 text-accent">
                        <Spinner /> {i.stage.replace("_", " ")}
                      </span>
                    ) : (
                      <>
                        <span className="block">
                          <span className="font-mono text-ink">{i.findings_count}</span> finding{i.findings_count === 1 ? "" : "s"} ·{" "}
                          {money(i.cost_usd)} · {seconds(i.duration_ms)}
                        </span>
                        <span className="block text-faint">{timeAgo(i.created_at)}</span>
                      </>
                    )}
                  </span>
                </Link>
              );
            })}
          </section>
        )}
      </div>
    </>
  );
}

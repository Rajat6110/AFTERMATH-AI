"use client";

import { useQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { Card, EmptyState, PageHeader } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { AuditEvent } from "@/lib/types";

const TONE: Record<string, string> = {
  failed: "text-seed",
  deleted: "text-seed",
  completed: "text-ok",
  connected: "text-accent",
};

export default function AuditPage() {
  const { data } = useQuery({
    queryKey: ["audit"],
    queryFn: () => api.get<AuditEvent[]>("/api/audit?limit=200"),
    refetchInterval: 5000,
  });
  return (
    <>
      <PageHeader
        section="System"
        icon={<ScrollText size={26} />}
        title="Audit log"
        description="Every repository access and analysis run, newest first."
      />
      {data && data.length === 0 ? (
        <EmptyState title="Nothing recorded yet">Events appear when you connect or scan a repository.</EmptyState>
      ) : (
        <Card bodyClassName="p-0">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line text-left text-xs text-faint">
                <th className="px-5 py-3 font-normal">When</th>
                <th className="py-3 font-normal">Action</th>
                <th className="py-3 font-normal">Target</th>
                <th className="py-3 font-normal">Actor</th>
                <th className="px-5 py-3 font-normal">Details</th>
              </tr>
            </thead>
            <tbody>
              {(data ?? []).map((e) => {
                const tone = Object.entries(TONE).find(([k]) => e.action.endsWith(k))?.[1] ?? "text-ink";
                return (
                  <tr key={e.id} className="border-b border-line/60 last:border-0">
                    <td className="px-5 py-2.5 whitespace-nowrap text-muted" title={e.created_at}>
                      {timeAgo(e.created_at)}
                    </td>
                    <td className={`py-2.5 font-mono ${tone}`}>{e.action}</td>
                    <td className="py-2.5 font-mono text-ink">{e.target ?? "—"}</td>
                    <td className="py-2.5 text-muted">{e.actor}</td>
                    <td className="max-w-md truncate px-5 py-2.5 font-mono text-xs text-faint">
                      {Object.keys(e.details).length ? JSON.stringify(e.details) : ""}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}
    </>
  );
}

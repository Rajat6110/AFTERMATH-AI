"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAiStatus, useInvestigations } from "@/lib/hooks";
import type { InvestigationBrief } from "@/lib/types";

export function InvestigateButton({ analysisId }: { analysisId: number }) {
  const router = useRouter();
  const qc = useQueryClient();
  const ai = useAiStatus();
  const past = useInvestigations({ analysisId, limit: 1 });
  const latest = past.data?.[0];
  const start = useMutation({
    mutationFn: () => api.post<InvestigationBrief>(`/api/analyses/${analysisId}/investigations`),
    onSuccess: (inv) => {
      qc.invalidateQueries({ queryKey: ["investigations"] });
      router.push(`/investigations/${inv.id}`);
    },
  });
  const off = ai.data && !ai.data.configured;
  const running = latest && (latest.status === "queued" || latest.status === "running");

  return (
    <div className="flex items-center gap-2">
      {latest && (
        <Link href={`/investigations/${latest.id}`} className="text-[13px] text-accent hover:underline">
          {running ? "Investigation running" : "Latest investigation"}
        </Link>
      )}
      {!running && (
        <Button
          onClick={() => start.mutate()}
          disabled={start.isPending || off}
          title={off ? "Set AFTERMATH_ANTHROPIC_API_KEY on the server to enable AI investigation" : "Five agents read the evidence and write a report"}
        >
          {start.isPending ? <Spinner /> : <Sparkles size={15} className="text-accent" />} Investigate with AI
        </Button>
      )}
      {start.isError && <span className="text-[12px] text-seed">{(start.error as Error).message}</span>}
    </div>
  );
}

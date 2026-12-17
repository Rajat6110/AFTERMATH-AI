"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Button, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAiProviders, useAiStatus, useInvestigations, usePublicAccount } from "@/lib/hooks";
import type { InvestigationBrief } from "@/lib/types";

const STORE = "aftermath.ai.choice";
type Choice = { provider: string; model: string };

function load(): Choice | null {
  try {
    return JSON.parse(localStorage.getItem(STORE) ?? "null");
  } catch {
    return null;
  }
}

export function InvestigateButton({ analysisId }: { analysisId: number }) {
  const router = useRouter();
  const qc = useQueryClient();
  const providers = useAiProviders();
  const past = useInvestigations({ analysisId, limit: 1 });
  const latest = past.data?.[0];
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState<Choice | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  const configured = (providers.data?.providers ?? []).filter((p) => p.configured);
  // The remembered choice if its provider is still configured, else the server's default.
  useEffect(() => {
    if (!providers.data || choice) return;
    const saved = load();
    if (saved && configured.some((p) => p.id === saved.provider)) setChoice(saved);
    else if (providers.data.provider) setChoice({ provider: providers.data.provider, model: providers.data.model ?? "" });
  }, [providers.data, configured, choice]);

  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const models = useQuery({
    queryKey: ["ai-models", choice?.provider],
    queryFn: () => api.get<{ models: string[]; error?: string }>(`/api/ai/providers/${choice!.provider}/models`),
    enabled: open && !!choice?.provider,
    staleTime: 10 * 60_000,
  });

  const start = useMutation({
    mutationFn: () => api.post<InvestigationBrief>(`/api/analyses/${analysisId}/investigations`, choice ?? undefined),
    onSuccess: (inv) => {
      if (choice) localStorage.setItem(STORE, JSON.stringify(choice));
      qc.invalidateQueries({ queryKey: ["investigations"] });
      router.push(`/investigations/${inv.id}`);
    },
  });

  const publicAccount = usePublicAccount();
  const aiStatus = useAiStatus();
  // A public account with no key of its own may have a few runs a day on the server's key.
  const shared = configured.length === 0 && (aiStatus.data?.shared_daily_limit ?? 0) > 0;
  const off = providers.data && configured.length === 0 && !shared;
  const running = latest && (latest.status === "queued" || latest.status === "running");
  const ready = shared || (!!choice?.provider && !!choice.model.trim());
  const label = configured.find((p) => p.id === choice?.provider)?.label;

  return (
    <div className="relative flex items-center gap-2" ref={ref}>
      {latest && (
        <Link href={`/investigations/${latest.id}`} className="text-[13px] text-accent hover:underline">
          {running ? "Investigation running" : "Latest investigation"}
        </Link>
      )}
      {!running && (
        <div className="flex">
          <Button
            onClick={() => (ready ? start.mutate() : setOpen(true))}
            disabled={start.isPending || off}
            className="rounded-r-none"
            title={
              off
                ? publicAccount
                  ? "Add your AI key in Settings to enable investigations"
                  : "Configure an AI provider on the server to enable investigations"
                : shared
                  ? "Runs on this server's shared AI allowance"
                  : `${label ?? ""} · ${choice?.model ?? ""}`
            }
          >
            {start.isPending ? <Spinner /> : <Sparkles size={15} className="text-accent" />} Investigate with AI
          </Button>
          <Button
            onClick={() => setOpen(!open)}
            disabled={off || shared}
            aria-label="Choose the provider and model"
            aria-expanded={open}
            className="rounded-l-none border-l-0 px-2"
          >
            <ChevronDown size={14} />
          </Button>
        </div>
      )}
      {open && (
        <div className="absolute top-full right-0 z-30 mt-1 w-80 rounded-xl border border-line-strong bg-panel p-4 shadow-2xl shadow-black/50" role="dialog" aria-label="Choose a model">
          <label className="block text-[12px] text-muted">
            Provider
            <select
              value={choice?.provider ?? ""}
              onChange={(e) => {
                const p = configured.find((x) => x.id === e.target.value);
                setChoice({ provider: e.target.value, model: p?.default_model ?? "" });
              }}
              className="mt-1 h-9 w-full rounded-lg border border-line-strong bg-panel-2 px-2 text-[13px] text-ink"
            >
              {!choice && <option value="">Choose…</option>}
              {configured.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <label className="mt-3 block text-[12px] text-muted">
            Model
            <input
              list="ai-model-list"
              value={choice?.model ?? ""}
              onChange={(e) => choice && setChoice({ ...choice, model: e.target.value })}
              placeholder={models.isLoading ? "Loading models…" : "Model id"}
              aria-label="Model"
              className="mt-1 h-9 w-full rounded-lg border border-line-strong bg-panel-2 px-2 font-mono text-[12.5px] text-ink placeholder:text-faint"
            />
            <datalist id="ai-model-list">
              {models.data?.models.map((m) => <option key={m} value={m} />)}
            </datalist>
          </label>
          <p className="mt-2 text-[11.5px] leading-snug text-faint">
            {models.data?.models.length
              ? `${models.data.models.length} models offered by this provider.`
              : models.data?.error
                ? "The provider did not list its models; type the model id."
                : "Type a model id or pick one from the list."}{" "}
            Every claim is checked against the code, whatever the model.
          </p>
          <Button variant="primary" className="mt-3 w-full" disabled={!ready || start.isPending} onClick={() => start.mutate()}>
            {start.isPending && <Spinner />} Investigate
          </Button>
        </div>
      )}
      {off && publicAccount && (
        <Link href="/settings" className="text-[12.5px] text-accent hover:underline">
          Add your AI key
        </Link>
      )}
      {start.isError && <span className="text-[12px] text-seed">{(start.error as Error).message}</span>}
    </div>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Card, Spinner, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import type { AiKeySummary } from "@/lib/types";

type KeyView = AiKeySummary & { providers: string[] };

const LABELS: Record<string, string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  gemini: "Google Gemini",
  openrouter: "OpenRouter",
  groq: "Groq",
  together: "Together AI",
  deepseek: "DeepSeek",
  mistral: "Mistral",
  fireworks: "Fireworks",
};

/** A public account's own provider key: saved encrypted, never shown again, used only for their runs. */
export function YourAiKeyCard() {
  const qc = useQueryClient();
  const view = useQuery({ queryKey: ["my-ai-key"], queryFn: () => api.get<KeyView>("/api/me/ai-key") });
  const [editing, setEditing] = useState(false);
  const [provider, setProvider] = useState("openrouter");
  const [model, setModel] = useState("");
  const [key, setKey] = useState("");

  const refresh = () => {
    for (const k of ["my-ai-key", "me", "ai-status", "ai-providers"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const save = useMutation({
    mutationFn: () => api.put<AiKeySummary>("/api/me/ai-key", { provider, model: model || null, key }),
    onSuccess: () => {
      setKey("");
      setEditing(false);
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: () => api.del("/api/me/ai-key"), onSuccess: refresh });

  const d = view.data;
  const form = editing || (d && !d.configured);
  return (
    <Card
      title={
        <span className="flex items-center gap-2" id="ai-key">
          <KeyRound size={15} className="text-accent" /> Your AI key
        </span>
      }
      subtitle="Investigations you start use this key, and only yours do. It is stored encrypted and never shown again."
    >
      {!d && <Spinner />}
      {d?.configured && !editing && (
        <>
          <StatRow label="Provider" value={LABELS[d.provider ?? ""] ?? d.provider} />
          <StatRow label="Model" value={<span className="font-mono text-[12.5px]">{d.model ?? "provider default"}</span>} />
          <StatRow label="Key" value={<span className="font-mono text-[12.5px]">{d.hint}</span>} />
          <div className="mt-4 flex gap-2">
            <Button onClick={() => setEditing(true)}>Replace key</Button>
            <Button onClick={() => remove.mutate()} disabled={remove.isPending} aria-label="Remove your AI key">
              {remove.isPending ? <Spinner /> : <Trash2 size={14} />} Remove
            </Button>
          </div>
        </>
      )}
      {d && form && (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <label className="block text-[12.5px] text-muted">
            Provider
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="mt-1 h-10 w-full rounded-lg border border-line-strong bg-panel-2 px-2 text-[13.5px] text-ink"
            >
              {d.providers.map((p) => (
                <option key={p} value={p}>
                  {LABELS[p] ?? p}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-[12.5px] text-muted">
            Model <span className="text-faint">(optional)</span>
            <input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="The provider's default"
              className="mt-1 h-10 w-full rounded-lg border border-line-strong bg-panel-2 px-2 font-mono text-[12.5px] text-ink placeholder:text-faint"
            />
          </label>
          <label className="block text-[12.5px] text-muted">
            API key
            <input
              type="password"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              autoComplete="off"
              spellCheck={false}
              placeholder="Paste the key from your provider"
              className="mt-1 h-10 w-full rounded-lg border border-line-strong bg-panel-2 px-2 font-mono text-[12.5px] text-ink placeholder:text-faint"
            />
          </label>
          {save.isError && <p className="text-[12.5px] text-seed">{(save.error as Error).message}</p>}
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={!key.trim() || save.isPending}>
              {save.isPending && <Spinner />} Save key
            </Button>
            {editing && (
              <Button type="button" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            )}
          </div>
          <p className="text-[12px] leading-relaxed text-faint">
            OpenRouter and Groq have free models. Without a key, everything except AI investigations still works.
          </p>
        </form>
      )}
    </Card>
  );
}

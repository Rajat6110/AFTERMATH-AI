"use client";

import { Pill } from "@/components/ui/primitives";
import { useAiProviders } from "@/lib/hooks";

/** Every supported model provider and whether this server can use it. Keys are never shown. */
export function AiProvidersCard() {
  const q = useAiProviders();
  const d = q.data;
  return (
    <section className="rounded-xl border border-line bg-panel lg:col-span-2" aria-label="AI providers">
      <header className="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-4">
        <h2 className="text-[13px] font-semibold tracking-[0.08em] text-ink uppercase">AI providers</h2>
        <span className="text-[12px] text-muted">
          Default: {d?.provider ? `${d.providers.find((p) => p.id === d.provider)?.label} · ${d.model ?? "choose a model"}` : "none configured"}
        </span>
      </header>
      <p className="px-5 pt-1 text-[12.5px] leading-relaxed text-muted">
        Investigations can use any provider below. Set its key on the API and the worker, then restart them; each investigation can
        pick its provider and model. Set <code className="text-ink">AFTERMATH_AI_PROVIDER</code> and{" "}
        <code className="text-ink">AFTERMATH_AI_MODEL</code> for the default.
      </p>
      <div className="mt-3 overflow-x-auto pb-2">
        <table className="w-full text-left text-[12.5px]" data-testid="ai-providers">
          <thead>
            <tr className="border-y border-line text-[11.5px] text-faint">
              <th className="px-5 py-2 font-medium">Provider</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Set</th>
              <th className="px-3 py-2 font-medium">Endpoint</th>
              <th className="px-5 py-2 font-medium">Default model</th>
            </tr>
          </thead>
          <tbody>
            {d?.providers.map((p) => (
              <tr key={p.id} className="border-b border-line/60 last:border-0 align-top">
                <td className="px-5 py-2.5">
                  <span className="text-ink">{p.label}</span>
                  {p.note && <span className="mt-0.5 block max-w-xs text-[11.5px] leading-snug text-faint">{p.note}</span>}
                </td>
                <td className="px-3 py-2.5">{p.configured ? <Pill tone="ok">configured</Pill> : <Pill tone="muted">not set</Pill>}</td>
                <td className="px-3 py-2.5 font-mono text-[11.5px] text-muted">
                  {[p.base_variable, p.key_variable].filter(Boolean).map((v) => (
                    <span key={v} className="block">
                      {v}
                    </span>
                  ))}
                  {p.also_reads.length > 0 && <span className="block text-faint">or {p.also_reads.join(" / ")}</span>}
                </td>
                <td className="px-3 py-2.5 font-mono text-[11.5px] text-faint">{p.base_url ?? "—"}</td>
                <td className="px-5 py-2.5 font-mono text-[11.5px] text-muted">{p.default_model ?? "chosen per investigation"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

import { KeyRound } from "lucide-react";

/** Shown wherever an investigation could start but the server has no API key. */
export function AiSetupNote() {
  return (
    <div className="flex gap-3 rounded-xl border border-warn/30 bg-warn/5 px-4 py-3" role="note">
      <KeyRound size={16} className="mt-0.5 shrink-0 text-warn" />
      <p className="text-[13px] leading-relaxed text-muted">
        AI investigation needs an Anthropic API key on the server. Set{" "}
        <code className="font-mono text-[12px] text-ink">AFTERMATH_ANTHROPIC_API_KEY</code> for the API and the worker, then
        restart them. Everything else in Aftermath works without it.
      </p>
    </div>
  );
}

"use client";

import Link from "next/link";
import { KeyRound } from "lucide-react";
import { usePublicAccount } from "@/lib/hooks";

/** Shown wherever an investigation could start but no AI key is available to this person. */
export function AiSetupNote() {
  const publicAccount = usePublicAccount();
  return (
    <div className="flex gap-3 rounded-xl border border-warn/30 bg-warn/5 px-4 py-3" role="note">
      <KeyRound size={16} className="mt-0.5 shrink-0 text-warn" />
      {publicAccount ? (
        <p className="text-[13px] leading-relaxed text-muted">
          AI investigations run on your own provider key.{" "}
          <Link href="/settings" className="text-accent hover:underline">
            Add your AI key in Settings
          </Link>
          . It is stored encrypted and used only for your investigations. OpenRouter and Groq offer free models.
          Everything else in Aftermath works without one.
        </p>
      ) : (
        <p className="text-[13px] leading-relaxed text-muted">
          AI investigation needs a model provider. Set a key such as{" "}
          <code className="font-mono text-[12px] text-ink">AFTERMATH_ANTHROPIC_API_KEY</code>,{" "}
          <code className="font-mono text-[12px] text-ink">AFTERMATH_OPENAI_API_KEY</code>,{" "}
          <code className="font-mono text-[12px] text-ink">AFTERMATH_GEMINI_API_KEY</code> or{" "}
          <code className="font-mono text-[12px] text-ink">AFTERMATH_OPENROUTER_API_KEY</code> (or point{" "}
          <code className="font-mono text-[12px] text-ink">AFTERMATH_OLLAMA_BASE_URL</code> at local models) on the API and
          the worker, then restart them. Settings lists every provider. Everything else in Aftermath works without one.
        </p>
      )}
    </div>
  );
}

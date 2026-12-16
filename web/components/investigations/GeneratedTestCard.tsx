"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, ChevronRight, Copy, Play, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAiStatus } from "@/lib/hooks";
import type { GeneratedTest, SideResult } from "@/lib/types";
import { seconds, TestStatusChip } from "./meta";

const VERDICT_TONE: Record<string, string> = {
  catches: "border-seed/40 bg-seed/5 text-seed",
  guards: "border-ok/40 bg-ok/5 text-ok",
  new: "border-info/40 bg-info/5 text-info",
  broken: "border-warn/40 bg-warn/5 text-warn",
  error: "border-warn/40 bg-warn/5 text-warn",
};

function Side({ label, r }: { label: string; r?: SideResult }) {
  const tone = !r ? "text-faint" : r.outcome === "passed" ? "text-ok" : r.outcome === "failed" ? "text-seed" : "text-warn";
  return (
    <div className="rounded-lg border border-line bg-bg px-3 py-2">
      <p className="text-[11.5px] text-faint">{label}</p>
      <p className={clsx("mt-0.5 text-[13px] font-medium capitalize", tone)}>{r ? r.outcome : "not run"}</p>
      {r && (
        <p className="mt-0.5 font-mono text-[11px] text-faint">
          {r.tests} test{r.tests === 1 ? "" : "s"} · {r.failures + r.errors} failing · {seconds(r.duration_ms)}
        </p>
      )}
    </div>
  );
}

export function GeneratedTestCard({ t, showSource = false }: { t: GeneratedTest; showSource?: boolean }) {
  const qc = useQueryClient();
  const [code, setCode] = useState(false);
  const [log, setLog] = useState(false);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["investigation"] });
    qc.invalidateQueries({ queryKey: ["generated-tests"] });
  };
  const approve = useMutation({ mutationFn: () => api.post(`/api/tests/${t.id}/approve`), onSuccess: refresh });
  const reject = useMutation({ mutationFn: () => api.post(`/api/tests/${t.id}/reject`), onSuccess: refresh });
  const busy = t.status === "approved" || t.status === "running";
  const ran = !!t.results?.verdict;
  const ai = useAiStatus();
  const canRun = ai.data?.sandbox.available ?? true;
  const [copied, setCopied] = useState(false);
  const runner = /\.(py)$/.test(t.test_path) ? `pytest ${t.test_path}` : `npx vitest run ${t.test_path}`;

  return (
    <article className="rounded-xl border border-line bg-panel p-4 print:break-inside-avoid" data-testid="generated-test">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <h3 className="min-w-0 flex-1 truncate font-mono text-[13px] text-ink">{t.test_path}</h3>
        <TestStatusChip status={t.status} />
      </header>
      {showSource && (t.analysis_title || t.repository_name) && (
        <p className="mt-1 text-[12px] text-faint">
          {t.repository_name} ·{" "}
          {t.investigation_id ? (
            <Link href={`/investigations/${t.investigation_id}`} className="text-accent hover:underline">
              {t.analysis_title ?? `analysis ${t.analysis_id}`}
            </Link>
          ) : (
            t.analysis_title
          )}
        </p>
      )}
      <p className="mt-2 max-w-[75ch] text-[13.5px] leading-relaxed text-muted">{t.rationale}</p>

      <button
        onClick={() => setCode(!code)}
        aria-expanded={code}
        className="mt-3 flex items-center gap-1 text-[12.5px] text-muted hover:text-ink print:hidden"
      >
        <ChevronRight size={13} className={clsx("transition-transform", code && "rotate-90")} />
        {code ? "Hide the test" : "Read the test before running it"}
      </button>
      {code && (
        <pre className="mt-2 max-h-96 overflow-auto rounded-lg border border-line bg-bg p-3 font-mono text-[12px] leading-relaxed text-ink/90">
          {t.code}
        </pre>
      )}
      <pre className="hidden whitespace-pre-wrap font-mono text-[11px] print:block">{t.code}</pre>

      {ran && (
        <div className="mt-3">
          <div className="grid grid-cols-2 gap-2">
            <Side label="Before the change" r={t.results.base} />
            <Side label="After the change" r={t.results.head} />
          </div>
          <p className={clsx("mt-2 rounded-lg border px-3 py-2 text-[13px]", VERDICT_TONE[t.results.verdict ?? "error"])}>
            {t.results.verdict_text}
          </p>
          {t.log && (
            <>
              <button
                onClick={() => setLog(!log)}
                aria-expanded={log}
                className="mt-2 flex items-center gap-1 text-[12.5px] text-muted hover:text-ink print:hidden"
              >
                <ChevronRight size={13} className={clsx("transition-transform", log && "rotate-90")} /> Sandbox log
              </button>
              {log && (
                <pre className="mt-2 max-h-80 overflow-auto rounded-lg border border-line bg-bg p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-muted">
                  {t.log}
                </pre>
              )}
            </>
          )}
        </div>
      )}

      <footer className="mt-4 flex flex-wrap items-center gap-2 print:hidden">
        {canRun ? (
          <Button
            variant={ran ? "secondary" : "primary"}
            size="sm"
            disabled={busy || approve.isPending}
            onClick={() => approve.mutate()}
            title="Runs once, in Docker, with no network access"
          >
            {busy ? <Spinner /> : <Play size={13} />}
            {busy ? (t.status === "running" ? "Running" : "Queued") : ran ? "Approve & run again" : "Approve & run"}
          </Button>
        ) : (
          <Button
            variant="primary"
            size="sm"
            onClick={async () => {
              await navigator.clipboard.writeText(t.code ?? "");
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1800);
            }}
            title="This server has no Docker sandbox; run the test in your own clone"
          >
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? "Copied" : "Copy test"}
          </Button>
        )}
        {!busy && t.status !== "rejected" && (
          <Button variant="ghost" size="sm" onClick={() => reject.mutate()} disabled={reject.isPending}>
            Reject
          </Button>
        )}
        {canRun ? (
          <span className="flex items-center gap-1.5 text-[12px] text-faint">
            <ShieldCheck size={13} /> Runs before and after the change, with no network, read-only and time-limited
          </span>
        ) : (
          <span className="text-[12.5px] text-muted">
            This server can&apos;t run tests. Save it as <code className="font-mono text-ink">{t.test_path}</code> in your
            clone and run <code className="font-mono text-ink">{runner}</code>.
          </span>
        )}
        {(approve.isError || reject.isError) && (
          <span className="text-[12px] text-seed">{((approve.error || reject.error) as Error).message}</span>
        )}
      </footer>
    </article>
  );
}

"use client";

import clsx from "clsx";
import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { GeneratedTestCard } from "@/components/investigations/GeneratedTestCard";
import { EmptyState, PageHeader } from "@/components/ui/primitives";
import { useAiStatus, useGeneratedTests } from "@/lib/hooks";

const FILTERS = [
  { key: "", label: "All" },
  { key: "proposed", label: "Awaiting approval" },
  { key: "running", label: "Running" },
  { key: "passed", label: "Pass after the change" },
  { key: "failed", label: "Fail after the change" },
  { key: "errored", label: "Could not run" },
  { key: "rejected", label: "Rejected" },
];

export default function TestsPage() {
  const [status, setStatus] = useState("");
  const tests = useGeneratedTests(status || undefined);
  const ai = useAiStatus();

  return (
    <>
      <PageHeader
        section="AI"
        title="Generated tests"
        icon={<FlaskConical size={26} />}
        description="Tests the agents wrote for their findings. Each runs only after you approve it, once before and once after the change, in a container with no network."
      />
      {ai.data && !ai.data.sandbox.available && (
        <p className="mb-4 rounded-lg border border-warn/30 bg-warn/5 px-4 py-3 text-[13px] text-warn" role="note">
          This server has no Docker sandbox ({ai.data.sandbox.mode === "docker" ? "Docker is not reachable" : "it is turned off"}), so
          tests can&apos;t run here. Read each one, copy it, and run it in your own clone; or run Aftermath where Docker is
          available to get the before-and-after verdict.
        </p>
      )}
      <div className="mb-4 flex flex-wrap gap-1.5" role="tablist" aria-label="Filter by status">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            role="tab"
            aria-selected={status === f.key}
            onClick={() => setStatus(f.key)}
            className={clsx(
              "h-8 rounded-full border px-3 text-[12.5px]",
              status === f.key ? "border-accent/50 bg-accent/10 text-ink" : "border-line-strong text-muted hover:text-ink",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>
      {tests.isLoading ? (
        <div className="h-40 animate-pulse rounded-xl bg-panel" />
      ) : !tests.data?.length ? (
        <EmptyState title={status ? "No tests with this status" : "No generated tests yet"}>
          Investigations propose up to three tests for what they find. They appear here and on the investigation&apos;s page.
        </EmptyState>
      ) : (
        <div className="grid gap-3 xl:grid-cols-2">
          {tests.data.map((t) => (
            <GeneratedTestCard key={t.id} t={t} showSource />
          ))}
        </div>
      )}
    </>
  );
}

import clsx from "clsx";
import { Pill } from "@/components/ui/primitives";
import type { AgentName, GeneratedTestStatus, InvestigationFinding } from "@/lib/types";

export const AGENTS: { name: AgentName; label: string }[] = [
  { name: "repository_analysis", label: "Repository analysis" },
  { name: "dependency_mapping", label: "Dependency mapping" },
  { name: "impact_assessment", label: "Impact assessment" },
  { name: "test_generation", label: "Test generation" },
  { name: "review", label: "Review" },
];

export const AGENT_LABEL = Object.fromEntries(AGENTS.map((a) => [a.name, a.label])) as Record<AgentName, string>;

const SEV = { high: "seed", medium: "warn", low: "info" } as const;

export function SeverityChip({ severity }: { severity: InvestigationFinding["severity"] }) {
  return (
    <Pill tone={SEV[severity]} className="uppercase tracking-wide">
      {severity}
    </Pill>
  );
}

const TEST_TONE: Record<GeneratedTestStatus, "muted" | "accent" | "ok" | "seed" | "warn"> = {
  proposed: "muted",
  approved: "accent",
  running: "accent",
  passed: "ok",
  failed: "seed",
  errored: "warn",
  rejected: "muted",
};

const TEST_LABEL: Record<GeneratedTestStatus, string> = {
  proposed: "awaiting approval",
  approved: "queued",
  running: "running",
  passed: "passes after the change",
  failed: "fails after the change",
  errored: "could not run",
  rejected: "rejected",
};

export function TestStatusChip({ status }: { status: GeneratedTestStatus }) {
  return (
    <Pill tone={TEST_TONE[status]} dot pulse={status === "running" || status === "approved"}>
      {TEST_LABEL[status]}
    </Pill>
  );
}

export function money(usd: number | null | undefined) {
  if (usd == null) return "—";
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`;
}

export function seconds(ms: number | null | undefined) {
  if (ms == null) return "—";
  return ms < 60_000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.floor(ms / 60_000)} min ${Math.round((ms % 60_000) / 1000)} s`;
}

export function tokens(n: number | null | undefined) {
  if (n == null) return "—";
  return n >= 1000 ? `${(n / 1000).toFixed(n >= 100_000 ? 0 : 1)}k` : String(n);
}

export function SideTag({ side }: { side: "base" | "head" }) {
  return (
    <span
      className={clsx(
        "rounded px-1 font-mono text-[10.5px]",
        side === "head" ? "bg-ok/10 text-ok" : "bg-info/10 text-info",
      )}
      title={side === "head" ? "After the change" : "Before the change"}
    >
      {side === "head" ? "after" : "before"}
    </span>
  );
}

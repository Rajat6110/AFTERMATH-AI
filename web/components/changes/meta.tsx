import clsx from "clsx";
import { Pill } from "@/components/ui/primitives";
import type { AnalysisBrief, ChangeKind, ChangedFile, RiskLevel } from "@/lib/types";

export const RISK_TONE = { high: "seed", medium: "warn", low: "ok" } as const;

export function RiskChip({
  level,
  score,
  className,
}: {
  level: RiskLevel | null | undefined;
  score?: number | null;
  className?: string;
}) {
  if (!level) return null;
  return (
    <Pill tone={RISK_TONE[level]} dot className={className}>
      {level} risk{score != null && <span className="font-mono opacity-80">{score}</span>}
    </Pill>
  );
}

export const CHANGE_LABEL: Record<ChangeKind, string> = {
  removed: "Removed",
  renamed: "Renamed",
  signature_changed: "Signature changed",
  moved: "Moved",
  body_changed: "Body changed",
  added: "Added",
  cosmetic: "Cosmetic",
};

/** Text colour for a change kind: red breaks callers, orange changes behaviour. */
export const CHANGE_TONE: Record<ChangeKind, string> = {
  removed: "text-seed",
  renamed: "text-seed",
  signature_changed: "text-seed",
  moved: "text-seed",
  body_changed: "text-blast",
  added: "text-ok",
  cosmetic: "text-faint",
};

export const STATUS_MARK: Record<ChangedFile["status"], { letter: string; className: string; label: string }> = {
  added: { letter: "A", className: "text-ok", label: "Added" },
  deleted: { letter: "D", className: "text-seed", label: "Deleted" },
  renamed: { letter: "R", className: "text-info", label: "Renamed" },
  modified: { letter: "M", className: "text-warn", label: "Modified" },
};

export function StatusLetter({ status }: { status: ChangedFile["status"] }) {
  const m = STATUS_MARK[status];
  return (
    <span className={clsx("w-3 shrink-0 text-center font-mono text-[11px] font-semibold", m.className)} title={m.label}>
      {m.letter}
    </span>
  );
}

export function Delta({ add, del, className }: { add: number; del: number; className?: string }) {
  return (
    <span className={clsx("font-mono text-[12px] tabular-nums", className)}>
      <span className="text-ok">+{add.toLocaleString()}</span> <span className="text-seed">−{del.toLocaleString()}</span>
    </span>
  );
}

const KIND_LABEL = { commit: "Commit", compare: "Compare", pr: "Pull request", diff: "Pasted diff" } as const;

export function analysisKindLabel(a: Pick<AnalysisBrief, "kind">) {
  return KIND_LABEL[a.kind];
}

/** "main ← feature", "a1b2c3d", "#42" — what the analysis looked at, in one line. */
export function refLine(a: AnalysisBrief): string {
  const short = (s: string | null) => (s ? s.slice(0, 7) : "?");
  // A ref typed as a full sha reads better shortened.
  const ref = (r: string | null, sha: string | null) => (r && !/^[0-9a-f]{12,40}$/.test(r) ? r : short(r ?? sha));
  if (a.kind === "pr") return `#${a.pr_number} · ${ref(a.base_ref, a.base_sha)} ← ${ref(a.head_ref, a.head_sha)}`;
  if (a.kind === "compare") return `${ref(a.base_ref, a.base_sha)} ← ${ref(a.head_ref, a.head_sha)}`;
  if (a.kind === "commit") return short(a.head_sha);
  return a.base_sha ? `against ${short(a.base_sha)}` : "pasted";
}

export function analysisTitle(a: AnalysisBrief): string {
  if (a.title) return a.title;
  if (a.kind === "diff") return "Pasted diff";
  return refLine(a);
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Card, Pill, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";

interface RepoGitHub {
  provider: string;
  installation_id: number | null;
  policy: { github_checks: boolean; review_comments: "off" | "approval"; fail_on_high: boolean };
  checks: Record<string, number>;
}

function Toggle({ on, onChange, label, hint, disabled }: { on: boolean; onChange: (v: boolean) => void; label: string; hint: string; disabled?: boolean }) {
  return (
    <label className={clsx("flex items-start gap-3 py-2.5", disabled ? "opacity-50" : "cursor-pointer")}>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!on)}
        className={clsx("mt-0.5 h-5 w-9 shrink-0 rounded-full border transition-colors", on ? "border-accent bg-accent/80" : "border-line-strong bg-panel-2")}
      >
        <span className={clsx("block h-3.5 w-3.5 rounded-full bg-ink transition-transform", on ? "translate-x-[18px]" : "translate-x-[2px]")} />
      </button>
      <span>
        <span className="block text-[13px] text-ink">{label}</span>
        <span className="block text-[12px] leading-snug text-muted">{hint}</span>
      </span>
    </label>
  );
}

/** Which GitHub writes Aftermath may make for this repository. All off until a person turns them on. */
export function GitHubPolicyCard({ repoId }: { repoId: number }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["repo-github", repoId], queryFn: () => api.get<RepoGitHub>(`/api/repos/${repoId}/github`) });
  const status = useQuery({
    queryKey: ["github-status"],
    queryFn: () => api.get<{ app_configured: boolean; webhook_secret_configured: boolean; webhook_url: string }>("/api/github/status"),
  });
  const save = useMutation({
    mutationFn: (body: Partial<RepoGitHub["policy"]>) => api.patch<RepoGitHub>(`/api/repos/${repoId}/github`, body),
    onSuccess: (d) => qc.setQueryData(["repo-github", repoId], d),
  });
  const d = q.data;
  if (!d || d.provider !== "github") return null;
  const p = d.policy;
  const done = d.checks.completed ?? 0;
  return (
    <Card title="GitHub" subtitle="What Aftermath may write to this repository's pull requests">
      <StatRow
        label="Aftermath GitHub App"
        value={d.installation_id ? <Pill tone="ok">installed</Pill> : <Pill tone="muted">not installed</Pill>}
      />
      <div className="mt-1 divide-y divide-line/60" data-testid="github-policy">
        <Toggle
          on={p.github_checks}
          onChange={(v) => save.mutate({ github_checks: v })}
          label="Post a check run on pull requests"
          hint="Risk, blast radius, top findings and tests to run, on every opened or updated pull request."
        />
        <Toggle
          on={p.review_comments === "approval"}
          onChange={(v) => save.mutate({ review_comments: v ? "approval" : "off" })}
          label="Allow review comments you approve"
          hint="Drafts come from investigations; each one is posted only when you click Post."
        />
        <Toggle
          on={p.fail_on_high}
          disabled={!p.github_checks}
          onChange={(v) => save.mutate({ fail_on_high: v })}
          label="Fail the check on high risk"
          hint="Otherwise the check is neutral, so it never blocks a merge on its own."
        />
      </div>
      {save.isError && <p className="mt-2 text-[12px] text-seed">{(save.error as Error).message}</p>}
      <p className="mt-3 text-[12px] leading-relaxed text-faint">
        {status.data?.webhook_secret_configured
          ? `Webhook: ${status.data.webhook_url}`
          : "Webhooks are off on this server (AFTERMATH_GITHUB_WEBHOOK_SECRET is not set)."}
        {done > 0 && ` · ${done} check run${done === 1 ? "" : "s"} posted`}
      </p>
    </Card>
  );
}

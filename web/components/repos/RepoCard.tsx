"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { FolderGit2, GitBranch } from "lucide-react";
import { Github } from "@/components/ui/GithubMark";
import Link from "next/link";
import { useState } from "react";
import { Avatars } from "@/components/ui/Avatars";
import { LanguageBar } from "@/components/ui/LanguageBar";
import { Pill, ProgressBar } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { compact, timeAgo } from "@/lib/format";
import type { Commit, Repo } from "@/lib/types";
import { analysisTitle } from "@/components/changes/meta";

const RISK_TEXT: Record<string, string> = { high: "text-seed", medium: "text-warn", low: "text-ok", none: "font-mono text-faint" };

export function RepoStatus({ repo }: { repo: Repo }) {
  const run = repo.latest_run;
  if (run && (run.status === "queued" || run.status === "running"))
    return (
      <Pill tone="accent" dot pulse>
        scanning
      </Pill>
    );
  if (run?.status === "failed" || repo.status === "failed")
    return <Pill tone="seed">scan failed</Pill>;
  if (repo.status === "ready") return <Pill tone="ok">indexed</Pill>;
  return <Pill tone="muted">pending</Pill>;
}

function RecentCommits({ repoId }: { repoId: number }) {
  const { data } = useQuery({
    queryKey: ["commits", repoId, 4],
    queryFn: () => api.get<Commit[]>(`/api/repos/${repoId}/commits?limit=4`),
  });
  return (
    <div className="absolute inset-x-3 top-[86px] z-30 rounded-lg border border-line-strong bg-panel-2 p-3 shadow-2xl shadow-black/60">
      <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.12em] text-faint">
        Recent commits
      </p>
      {!data ? (
        <p className="text-xs text-muted">Loading…</p>
      ) : data.length === 0 ? (
        <p className="text-xs text-muted">No commits yet</p>
      ) : (
        <ul className="space-y-2">
          {data.map((c) => (
            <li key={c.sha} className="text-xs">
              <p className="truncate text-ink">{c.subject}</p>
              <p className="mt-0.5 font-mono text-[11px] text-faint">
                {c.sha.slice(0, 7)} · {c.author} · {timeAgo(c.authored_at)}
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function RepoCard({ repo }: { repo: Repo }) {
  const [hover, setHover] = useState(false);
  const s = repo.stats ?? {};
  const run = repo.latest_run;
  const scanning = run && (run.status === "queued" || run.status === "running");
  const ProviderIcon = repo.provider === "github" ? Github : FolderGit2;

  return (
    <div
      className="relative"
      onMouseEnter={() => repo.status === "ready" && setHover(true)}
      onMouseLeave={() => setHover(false)}
    >
      <Link
        href={`/repos/${repo.id}`}
        className={clsx(
          "flex h-full flex-col rounded-xl border bg-panel p-4 transition-colors",
          scanning ? "border-accent/40" : "border-line hover:border-line-strong",
        )}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="flex items-center gap-1.5 text-xs text-muted">
              <ProviderIcon size={13} />
              {repo.owner}
            </p>
            <h3 className="mt-0.5 truncate text-[16px] font-semibold text-ink">{repo.name}</h3>
          </div>
          <RepoStatus repo={repo} />
        </div>
        <p className="mt-2 flex items-center gap-1.5 font-mono text-[11px] text-faint">
          <GitBranch size={12} />
          {repo.default_branch ?? "default"}
          {repo.latest_revision && <span>@ {repo.latest_revision.commit_sha.slice(0, 7)}</span>}
          <span className="ml-auto font-sans">{timeAgo(repo.last_scanned_at)}</span>
        </p>

        {scanning && run ? (
          <div className="mt-4 space-y-2">
            <ProgressBar value={run.progress} />
            <p className="truncate text-xs text-muted">
              <span className="text-accent">{run.stage}</span> · {run.message ?? "Working"}
            </p>
          </div>
        ) : run?.status === "failed" ? (
          <p className="mt-4 line-clamp-2 rounded-md border border-seed/30 bg-seed/5 px-2.5 py-2 text-xs text-seed">
            {run.error ?? "Scan failed"}
          </p>
        ) : (
          <div className="mt-4">
            <LanguageBar languages={s.languages} max={3} />
          </div>
        )}

        <dl className="mt-4 grid grid-cols-4 gap-2 border-t border-line pt-3">
          {[
            ["Files", compact(s.file_count)],
            ["Lines", compact(s.loc)],
            ["Deps", compact(s.graph?.edges)],
          ].map(([k, v]) => (
            <div key={k}>
              <dt className="text-[11px] text-faint">{k}</dt>
              <dd className="font-mono text-sm text-ink tabular-nums">{v}</dd>
            </div>
          ))}
          <div title={repo.latest_analysis ? `Last analysed change: ${analysisTitle(repo.latest_analysis)}` : "No change analysed yet"}>
            <dt className="text-[11px] text-faint">Last risk</dt>
            <dd className={clsx("text-sm font-medium capitalize", RISK_TEXT[repo.latest_analysis?.risk_level ?? "none"])}>
              {repo.latest_analysis?.risk_level ?? "—"}
            </dd>
          </div>
        </dl>

        <div className="mt-auto flex items-center justify-between pt-4">
          <Avatars people={s.contributors ?? []} total={s.contributor_count} />
          <span className="text-[11px] text-faint">
            {s.commits_scanned ? `${s.commits_scanned} commits read` : ""}
          </span>
        </div>
      </Link>
      {hover && <RecentCommits repoId={repo.id} />}
    </div>
  );
}

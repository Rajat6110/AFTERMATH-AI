"use client";

import { GitHubPolicyCard } from "@/components/github/GitHubPolicyCard";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderGit2, GitBranch, RefreshCw, Trash2, Waypoints } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { FilePreview } from "@/components/repos/FilePreview";
import { FileTree } from "@/components/repos/FileTree";
import { Hotspots } from "@/components/repos/Hotspots";
import { RepoStatus } from "@/components/repos/RepoCard";
import { Avatars } from "@/components/ui/Avatars";
import { LanguageBar } from "@/components/ui/LanguageBar";
import { Button, Card, EmptyState, PageHeader, ProgressBar, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { bytes, compact, EXCLUSION_LABELS, timeAgo } from "@/lib/format";
import { useRepo } from "@/lib/hooks";
import type { Commit, FileEntry, Run, Tree } from "@/lib/types";

export default function RepoPage() {
  const id = Number(useParams<{ id: string }>().id);
  const router = useRouter();
  const qc = useQueryClient();
  const repo = useRepo(id);
  const [selected, setSelected] = useState<FileEntry | null>(null);
  const scanning = repo.data?.latest_run && ["queued", "running"].includes(repo.data.latest_run.status);
  const revId = repo.data?.latest_revision?.id;

  const tree = useQuery({
    queryKey: ["tree", id, revId],
    queryFn: () => api.get<Tree>(`/api/repos/${id}/tree`),
    enabled: !!revId,
  });
  const commits = useQuery({
    queryKey: ["commits", id, 15, revId],
    queryFn: () => api.get<Commit[]>(`/api/repos/${id}/commits?limit=15`),
    enabled: !!revId,
  });
  const rescan = useMutation({
    mutationFn: () => api.post<Run>(`/api/repos/${id}/scan`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["repo", id] }),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/repos/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["repos"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
      router.push("/");
    },
  });

  if (repo.isError) return <EmptyState title="Repository not found">It may have been removed.</EmptyState>;
  if (!repo.data) return <div className="h-40 animate-pulse rounded-xl bg-panel" />;

  const r = repo.data;
  const s = r.stats ?? {};
  const run = r.latest_run;

  return (
    <>
      <PageHeader
        section={r.owner}
        icon={<FolderGit2 size={26} />}
        title={r.name}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[13px]">
            <span className="flex items-center gap-1.5">
              <GitBranch size={13} /> {r.default_branch ?? "default"}
            </span>
            {r.latest_revision && (
              <span title={r.latest_revision.message ?? ""}>
                @ {r.latest_revision.commit_sha.slice(0, 10)}
              </span>
            )}
            <span className="font-sans">scanned {timeAgo(r.last_scanned_at)}</span>
            <RepoStatus repo={r} />
          </span>
        }
        actions={
          <>
            <Link href={`/explorer?repo=${r.id}`}>
              <Button variant="secondary" disabled={r.status !== "ready"}>
                <Waypoints size={15} /> Open explorer
              </Button>
            </Link>
            <Button variant="secondary" onClick={() => rescan.mutate()} disabled={!!scanning || rescan.isPending}>
              <RefreshCw size={15} className={scanning ? "animate-spin" : ""} /> Re-scan
            </Button>
            <Button
              variant="danger"
              onClick={() => confirm(`Remove ${r.full_name} and its index?`) && remove.mutate()}
              aria-label="Remove repository"
            >
              <Trash2 size={15} />
            </Button>
          </>
        }
      />

      {scanning && run && (
        <div className="mb-6 rounded-xl border border-accent/40 bg-accent/5 p-4">
          <div className="mb-2 flex justify-between text-[13px]">
            <span className="text-accent">
              {run.stage} · <span className="text-muted">{run.message}</span>
            </span>
            <span className="font-mono text-muted">{run.progress}%</span>
          </div>
          <ProgressBar value={run.progress} />
        </div>
      )}
      {run?.status === "failed" && (
        <div className="mb-6 rounded-xl border border-seed/40 bg-seed/5 p-4 text-[13px] text-seed">
          Last scan failed: <span className="font-mono">{run.error}</span>
        </div>
      )}

      {!r.latest_revision ? (
        <EmptyState title="Waiting for the first scan">The file tree appears once indexing finishes.</EmptyState>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[300px_minmax(0,1fr)] 2xl:grid-cols-[300px_minmax(0,1fr)_320px]">
          <Card title="Files" subtitle={`${s.file_count ?? 0} indexed · ${s.excluded_count ?? 0} excluded`}>
            {tree.data ? (
              <FileTree files={tree.data.files} selected={selected?.path ?? null} onSelect={setSelected} />
            ) : (
              <p className="text-sm text-muted">Loading…</p>
            )}
          </Card>

          {selected ? (
            <FilePreview repoId={id} file={selected} onClose={() => setSelected(null)} />
          ) : (
            <div className="space-y-5">
              {repo.data?.latest_revision && <Hotspots repoId={id} />}
              <Card title="Languages" subtitle="Share of lines in source files">
                <LanguageBar languages={s.languages} max={8} />
                <table className="mt-4 w-full text-[13px]">
                  <thead>
                    <tr className="text-left text-xs text-faint">
                      <th className="pb-2 font-normal">Language</th>
                      <th className="pb-2 text-right font-normal">Files</th>
                      <th className="pb-2 text-right font-normal">Lines</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(s.languages ?? []).slice(0, 12).map((l) => (
                      <tr key={l.name} className="border-t border-line/70">
                        <td className="py-2 text-ink">
                          {l.name} {!l.is_code && <span className="text-xs text-faint">(non-code)</span>}
                        </td>
                        <td className="py-2 text-right font-mono text-muted">{l.files}</td>
                        <td className="py-2 text-right font-mono text-muted">{compact(l.loc)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
              <div className="grid gap-5 md:grid-cols-2">
                <Card title="Index">
                  <StatRow label="Files indexed" value={s.file_count ?? 0} />
                  <StatRow label="Lines" value={compact(s.loc)} />
                  <StatRow label="Source lines" value={compact(s.code_loc)} />
                  <StatRow label="Indexed size" value={bytes(s.size_bytes)} />
                  <StatRow label="Total in repository" value={s.total_files ?? 0} />
                </Card>
                <Card title="Left out" subtitle="Listed, never read">
                  {Object.entries(s.excluded_by_reason ?? {}).length === 0 ? (
                    <p className="text-[13px] text-muted">Nothing was excluded.</p>
                  ) : (
                    Object.entries(s.excluded_by_reason ?? {})
                      .sort((a, b) => b[1] - a[1])
                      .map(([k, v]) => <StatRow key={k} label={EXCLUSION_LABELS[k] ?? k} value={v} />)
                  )}
                </Card>
              </div>
            </div>
          )}

          <div className="space-y-5 lg:col-span-2 2xl:col-span-1">
            <Card title="Contributors" subtitle={`From the last ${s.commits_scanned ?? 0} commits`}>
              <Avatars people={s.contributors ?? []} total={s.contributor_count} />
              <ul className="mt-3 space-y-1.5">
                {(s.contributors ?? []).slice(0, 5).map((c) => (
                  <li key={c.name} className="flex justify-between text-[13px]">
                    <span className="truncate text-ink">{c.name}</span>
                    <span className="font-mono text-muted">{c.commits}</span>
                  </li>
                ))}
              </ul>
            </Card>
            <GitHubPolicyCard repoId={id} />
            <Card title="Recent commits">
              <ul className="space-y-3">
                {(commits.data ?? []).map((c) => (
                  <li key={c.sha} className="text-[13px]">
                    <p className="line-clamp-2 text-ink">{c.subject}</p>
                    <p className="mt-0.5 font-mono text-[11px] text-faint">
                      {c.sha.slice(0, 7)} · {c.author} · {timeAgo(c.authored_at)}
                    </p>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

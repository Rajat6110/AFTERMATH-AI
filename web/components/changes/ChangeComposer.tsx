"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ClipboardPaste, GitCommitHorizontal, GitCompareArrows, GitPullRequest } from "lucide-react";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { Button, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { AnalysisBrief, AnalysisKind, Commit, PullRequest, Repo } from "@/lib/types";
import { RiskChip } from "./meta";

type Body = { kind: AnalysisKind; commit?: string; base?: string; head?: string; pr?: number; diff?: string; title?: string };

const TABS: { kind: AnalysisKind; label: string; icon: ReactNode }[] = [
  { kind: "commit", label: "Commit", icon: <GitCommitHorizontal size={14} /> },
  { kind: "compare", label: "Compare", icon: <GitCompareArrows size={14} /> },
  { kind: "pr", label: "Pull request", icon: <GitPullRequest size={14} /> },
  { kind: "diff", label: "Paste diff", icon: <ClipboardPaste size={14} /> },
];

const field =
  "h-9 w-full rounded-lg border border-line-strong bg-panel-2 px-3 font-mono text-[13px] text-ink placeholder:text-faint focus:border-accent/60 focus:outline-none";

export function ChangeComposer({ repos, initialRepo }: { repos: Repo[]; initialRepo?: number }) {
  const router = useRouter();
  const qc = useQueryClient();
  const [repoId, setRepoId] = useState(initialRepo || repos[0]?.id || 0);
  const [tab, setTab] = useState<AnalysisKind>("commit");
  const repo = repos.find((r) => r.id === repoId);

  useEffect(() => {
    if (initialRepo) setRepoId(initialRepo);
  }, [initialRepo]);

  const run = useMutation({
    mutationFn: (body: Body) => api.post<AnalysisBrief>(`/api/repos/${repoId}/analyses`, body),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ["analyses"] });
      router.push(`/changes/${a.id}`);
    },
  });

  return (
    <section className="rounded-xl border border-line bg-panel" aria-label="Analyse a change">
      <header className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-4">
        <div className="mr-auto">
          <h2 className="text-[15px] font-semibold text-ink">Blast a diff</h2>
          <p className="mt-0.5 text-[13px] text-muted">Pick a change and see every file it can reach.</p>
        </div>
        <select
          value={repoId}
          onChange={(e) => setRepoId(Number(e.target.value))}
          aria-label="Repository"
          className="h-9 rounded-lg border border-line-strong bg-panel-2 px-3 font-mono text-[13px] text-ink"
        >
          {repos.map((r) => (
            <option key={r.id} value={r.id}>
              {r.full_name}
            </option>
          ))}
        </select>
      </header>

      <div className="flex gap-1 border-b border-line px-3" role="tablist" aria-label="Change source">
        {TABS.map((t) => (
          <button
            key={t.kind}
            role="tab"
            aria-selected={tab === t.kind}
            onClick={() => {
              setTab(t.kind);
              run.reset();
            }}
            className={clsx(
              "-mb-px flex items-center gap-2 border-b-2 px-3 py-2.5 text-[13px] font-medium",
              tab === t.kind ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink",
            )}
          >
            {t.icon}
            {t.label}
          </button>
        ))}
      </div>

      <div className="p-5">
        {!repo ? null : tab === "commit" ? (
          <CommitTab key={repo.id} repo={repo} busy={run.isPending} onRun={(b) => run.mutate(b)} />
        ) : tab === "compare" ? (
          <CompareTab key={repo.id} repo={repo} busy={run.isPending} onRun={(b) => run.mutate(b)} />
        ) : tab === "pr" ? (
          <PullTab key={repo.id} repo={repo} busy={run.isPending} onRun={(b) => run.mutate(b)} />
        ) : (
          <PasteTab key={repo.id} repo={repo} busy={run.isPending} onRun={(b) => run.mutate(b)} />
        )}
        {run.isError && (
          <p role="alert" className="mt-3 rounded-md border border-seed/30 bg-seed/5 px-3 py-2 text-[13px] text-seed">
            {(run.error as Error).message}
          </p>
        )}
      </div>
    </section>
  );
}

type TabProps = { repo: Repo; busy: boolean; onRun: (b: Body) => void };

function CommitTab({ repo, busy, onRun }: TabProps) {
  const [sha, setSha] = useState("");
  const commits = useQuery({
    queryKey: ["commits", repo.id, 8],
    queryFn: () => api.get<Commit[]>(`/api/repos/${repo.id}/commits?limit=8`),
  });
  return (
    <div>
      <p className="mb-2 text-[12px] text-muted">Recent commits on {repo.default_branch ?? "the default branch"}</p>
      <ul className="divide-y divide-line/70 overflow-hidden rounded-lg border border-line" data-testid="commit-presets">
        {commits.isLoading && <li className="px-3 py-3 text-[13px] text-muted">Loading commits…</li>}
        {commits.data?.length === 0 && <li className="px-3 py-3 text-[13px] text-muted">No commits were read.</li>}
        {commits.data?.map((c) => (
          <li key={c.sha}>
            <button
              disabled={busy || c.parents.length === 0}
              onClick={() => onRun({ kind: "commit", commit: c.sha })}
              title={c.parents.length === 0 ? "The first commit has no parent to compare with" : `Analyse ${c.sha.slice(0, 7)}`}
              className="group flex w-full items-baseline gap-3 px-3 py-2 text-left hover:bg-panel-2 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <span className="font-mono text-[12px] text-accent">{c.sha.slice(0, 7)}</span>
              <span className="min-w-0 flex-1 truncate text-[13px] text-ink">{c.subject}</span>
              <span className="shrink-0 text-[12px] text-faint">
                {c.author} · {timeAgo(c.authored_at)}
              </span>
              <span className="shrink-0 text-[12px] text-accent opacity-0 group-hover:opacity-100">Analyse</span>
            </button>
          </li>
        ))}
      </ul>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (sha.trim()) onRun({ kind: "commit", commit: sha.trim() });
        }}
      >
        <input value={sha} onChange={(e) => setSha(e.target.value)} placeholder="Or a commit sha" aria-label="Commit sha" className={field} />
        <Button type="submit" variant="primary" disabled={busy || !sha.trim()} className="shrink-0 whitespace-nowrap">
          {busy && <Spinner />} Analyse commit
        </Button>
      </form>
    </div>
  );
}

function CompareTab({ repo, busy, onRun }: TabProps) {
  const branches = useQuery({
    queryKey: ["branches", repo.id],
    queryFn: () => api.get<{ default: string | null; branches: string[] }>(`/api/repos/${repo.id}/branches`),
    staleTime: 60_000,
  });
  const [base, setBase] = useState(repo.default_branch ?? "");
  const [head, setHead] = useState("");
  const listId = `branches-${repo.id}`;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (head.trim()) onRun({ kind: "compare", base: base.trim() || undefined, head: head.trim() });
      }}
    >
      <p className="mb-3 text-[13px] leading-relaxed text-muted">
        Everything on <span className="text-ink">head</span> since it left <span className="text-ink">base</span>, like a pull request would
        show it. Branches or commit shas both work.
      </p>
      <datalist id={listId}>
        {branches.data?.branches.map((b) => <option key={b} value={b} />)}
      </datalist>
      <div className="grid gap-3 sm:grid-cols-[1fr_auto_1fr] sm:items-end">
        <label className="text-[12px] text-muted">
          Base
          <input list={listId} value={base} onChange={(e) => setBase(e.target.value)} placeholder="main" className={clsx(field, "mt-1")} />
        </label>
        <span className="hidden pb-2 font-mono text-muted sm:block" aria-hidden>
          ←
        </span>
        <label className="text-[12px] text-muted">
          Head
          <input
            list={listId}
            value={head}
            onChange={(e) => setHead(e.target.value)}
            placeholder={branches.data?.branches.find((b) => b !== base) ?? "feature-branch"}
            className={clsx(field, "mt-1")}
            aria-label="Head branch"
          />
        </label>
      </div>
      <div className="mt-4 flex items-center justify-between gap-3">
        <span className="text-[12px] text-faint">
          {branches.isLoading ? "Reading branches…" : `${branches.data?.branches.length ?? 0} branches on the remote`}
        </span>
        <Button type="submit" variant="primary" disabled={busy || !head.trim()}>
          {busy && <Spinner />} Compare
        </Button>
      </div>
    </form>
  );
}

function PullTab({ repo, busy, onRun }: TabProps) {
  const [num, setNum] = useState("");
  const pulls = useQuery({
    queryKey: ["pulls", repo.id],
    queryFn: () => api.get<{ available: boolean; pulls: PullRequest[] }>(`/api/repos/${repo.id}/pulls`),
    enabled: repo.provider === "github",
    staleTime: 60_000,
  });
  if (repo.provider !== "github")
    return <p className="text-[13px] text-muted">Pull requests are read from GitHub. This repository is not hosted there; use Compare instead.</p>;
  return (
    <div>
      {pulls.isLoading ? (
        <p className="text-[13px] text-muted">Reading open pull requests…</p>
      ) : pulls.data?.available && pulls.data.pulls.length > 0 ? (
        <ul className="max-h-72 divide-y divide-line/70 overflow-y-auto rounded-lg border border-line">
          {pulls.data.pulls.map((p) => (
            <li key={p.number}>
              <button
                disabled={busy}
                onClick={() => onRun({ kind: "pr", pr: p.number })}
                className="flex w-full items-baseline gap-3 px-3 py-2 text-left hover:bg-panel-2 disabled:opacity-50"
              >
                <span className="font-mono text-[12px] text-accent">#{p.number}</span>
                <span className="min-w-0 flex-1 truncate text-[13px] text-ink">{p.title}</span>
                {p.draft && <span className="text-[11px] text-faint">draft</span>}
                {p.analysis ? (
                  p.analysis.status === "done" ? (
                    <RiskChip level={p.analysis.risk_level} />
                  ) : p.analysis.status === "failed" ? (
                    <span className="text-[11px] text-seed">analysis failed</span>
                  ) : (
                    <span className="text-[11px] text-accent">analysing</span>
                  )
                ) : (
                  <span className="text-[11px] text-faint">not analysed</span>
                )}
                <span className="shrink-0 font-mono text-[11px] text-faint">
                  {p.base} ← {p.head}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[13px] text-muted">
          {pulls.data?.available ? "No open pull requests." : "GitHub did not list pull requests (rate limit or a private repository). Enter a number instead."}
        </p>
      )}
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (Number(num) > 0) onRun({ kind: "pr", pr: Number(num) });
        }}
      >
        <input value={num} onChange={(e) => setNum(e.target.value.replace(/\D/g, ""))} placeholder="Pull request number" aria-label="Pull request number" className={field} inputMode="numeric" />
        <Button type="submit" variant="primary" disabled={busy || !num}>
          {busy && <Spinner />} Analyse
        </Button>
      </form>
    </div>
  );
}

function PasteTab({ repo, busy, onRun }: TabProps) {
  const [diff, setDiff] = useState("");
  const [title, setTitle] = useState("");
  const sha = repo.latest_revision?.commit_sha.slice(0, 7);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (diff.trim()) onRun({ kind: "diff", diff, title: title.trim() || undefined });
      }}
    >
      <p className="mb-2 text-[13px] leading-relaxed text-muted">
        A unified diff, as <code className="font-mono text-[12px] text-ink">git diff</code> prints it. It is applied to the scanned revision
        {sha && <span className="font-mono text-ink"> {sha}</span>}.
      </p>
      <textarea
        value={diff}
        onChange={(e) => setDiff(e.target.value)}
        placeholder={"diff --git a/app/models.py b/app/models.py\n--- a/app/models.py\n+++ b/app/models.py\n@@ -10,7 +10,7 @@"}
        aria-label="Unified diff"
        spellCheck={false}
        className="h-48 w-full resize-y rounded-lg border border-line-strong bg-bg p-3 font-mono text-[12px] leading-relaxed text-ink placeholder:text-faint focus:border-accent/60 focus:outline-none"
      />
      <div className="mt-3 flex gap-2">
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title (optional)" aria-label="Title" className={clsx(field, "font-sans")} />
        <Button type="submit" variant="primary" disabled={busy || !diff.trim()}>
          {busy && <Spinner />} Analyse diff
        </Button>
      </div>
    </form>
  );
}

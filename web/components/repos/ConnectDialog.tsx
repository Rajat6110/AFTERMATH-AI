"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Lock, X, XCircle } from "lucide-react";
import { Github } from "@/components/ui/GithubMark";
import { AnimatePresence } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Modal } from "@/components/ui/Overlay";
import { Button, ProgressBar, Spinner } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import type { Repo, Run } from "@/lib/types";

interface GithubRepos {
  configured: boolean;
  repositories: { full_name: string; private: boolean; language: string | null; url: string }[];
}

const EXAMPLES = ["pallets/itsdangerous", "pallets/click", "encode/httpx"];

function useRunStream(runId: number | null) {
  const [run, setRun] = useState<Run | null>(null);
  useEffect(() => {
    if (runId == null) return;
    const es = new EventSource(`/api/runs/${runId}/events`);
    const onData = (e: MessageEvent) => setRun(JSON.parse(e.data));
    es.addEventListener("progress", onData);
    es.addEventListener("end", (e) => {
      onData(e as MessageEvent);
      es.close();
    });
    // If the stream drops (proxy, network), fall back to polling.
    let poll: ReturnType<typeof setInterval> | null = null;
    es.onerror = () => {
      es.close();
      poll ??= setInterval(async () => {
        const r = await api.get<Run>(`/api/runs/${runId}`).catch(() => null);
        if (r) setRun(r);
        if (r && (r.status === "done" || r.status === "failed") && poll) clearInterval(poll);
      }, 1000);
    };
    return () => {
      es.close();
      if (poll) clearInterval(poll);
    };
  }, [runId]);
  return run;
}

export function ConnectDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [url, setUrl] = useState("");
  const [branch, setBranch] = useState("");
  const [created, setCreated] = useState<{ repo: Repo; runId: number } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const run = useRunStream(created?.runId ?? null);

  const github = useQuery({
    queryKey: ["github-repos"],
    queryFn: () => api.get<GithubRepos>("/api/github/repos"),
    enabled: open,
    retry: 0,
  });

  const connect = useMutation({
    mutationFn: () =>
      api.post<{ repository: Repo; run: Run }>("/api/repos", {
        url: url.trim(),
        branch: branch.trim() || null,
      }),
    onSuccess: (res) => {
      setCreated({ repo: res.repository, runId: res.run.id });
      qc.invalidateQueries({ queryKey: ["repos"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });

  useEffect(() => {
    if (run?.status === "done" || run?.status === "failed") {
      qc.invalidateQueries({ queryKey: ["repos"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    }
  }, [run?.status, qc]);

  useEffect(() => {
    if (open) setTimeout(() => inputRef.current?.focus(), 30);
    else {
      setUrl("");
      setBranch("");
      setCreated(null);
      connect.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const done = run?.status === "done";
  const failed = run?.status === "failed";

  return (
    <AnimatePresence>
      {open && (
        <Modal key="connect" onClose={onClose} labelledBy="connect-title" className="max-w-xl">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <h2 id="connect-title" className="text-[15px] font-semibold">
              Connect a repository
            </h2>
            <button onClick={onClose} className="text-muted hover:text-ink" aria-label="Close">
              <X size={18} />
            </button>
          </div>

          {!created ? (
            <form
              className="space-y-4 p-5"
              onSubmit={(e) => {
                e.preventDefault();
                if (url.trim()) connect.mutate();
              }}
            >
              <label className="block">
                <span className="text-[13px] text-muted">Repository URL</span>
                <input
                  ref={inputRef}
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="https://github.com/owner/repository  or  owner/repository"
                  className="mt-1.5 h-10 w-full rounded-lg border border-line-strong bg-bg px-3 font-mono text-sm text-ink placeholder:text-faint focus:border-accent focus:outline-none"
                />
              </label>
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                Try
                {EXAMPLES.map((ex) => (
                  <button
                    type="button"
                    key={ex}
                    onClick={() => setUrl(ex)}
                    className="rounded-md border border-line bg-panel-2 px-2 py-1 font-mono text-[11px] text-ink hover:border-accent/50"
                  >
                    {ex}
                  </button>
                ))}
              </div>
              <label className="block">
                <span className="text-[13px] text-muted">Branch (optional — default branch if empty)</span>
                <input
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  placeholder="main"
                  className="mt-1.5 h-9 w-48 rounded-lg border border-line-strong bg-bg px-3 font-mono text-sm text-ink placeholder:text-faint focus:border-accent focus:outline-none"
                />
              </label>

              {github.data?.configured && github.data.repositories.length > 0 && (
                <div>
                  <p className="mb-1.5 text-[13px] text-muted">Your GitHub repositories</p>
                  <ul className="max-h-40 overflow-y-auto rounded-lg border border-line">
                    {github.data.repositories.map((r) => (
                      <li key={r.full_name}>
                        <button
                          type="button"
                          onClick={() => setUrl(r.url)}
                          className="flex w-full items-center gap-2 px-3 py-1.5 text-left font-mono text-xs text-ink hover:bg-panel-2"
                        >
                          <Github size={12} className="text-muted" />
                          {r.full_name}
                          {r.private && <Lock size={11} className="text-warn" />}
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
      )}

              <p className="rounded-lg border border-line bg-bg/60 px-3 py-2.5 text-xs leading-relaxed text-muted">
                Aftermath makes a read-only copy and never runs code from it. Files that look like
                secrets (<span className="font-mono">.env</span>, keys, credentials) are listed but never
                read. {github.data && !github.data.configured && "Private repositories need a GitHub token on the server — see Settings."}
              </p>

              {connect.error && (
                <p className="rounded-lg border border-seed/40 bg-seed/5 px-3 py-2 text-[13px] text-seed">
                  {connect.error instanceof ApiError ? connect.error.message : "Could not connect."}
                </p>
      )}

              <div className="flex justify-end gap-2 pt-1">
                <Button type="button" variant="ghost" onClick={onClose}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" disabled={!url.trim() || connect.isPending}>
                  {connect.isPending && <Spinner />}
                  Connect and scan
                </Button>
              </div>
            </form>
          ) : (
            <div className="space-y-4 p-5">
              <div className="flex items-center gap-3">
                {done ? (
                  <CheckCircle2 className="text-ok" size={20} />
                ) : failed ? (
                  <XCircle className="text-seed" size={20} />
                ) : (
                  <Spinner className="text-accent" />
      )}
                <div>
                  <p className="font-mono text-sm text-ink">{created.repo.full_name}</p>
                  <p className="text-xs text-muted">
                    {done ? run?.message : failed ? "Scan failed" : `${run?.stage ?? "queued"} · ${run?.message ?? "Waiting for a worker"}`}
                  </p>
                </div>
                <span className="ml-auto font-mono text-sm text-muted">{run?.progress ?? 0}%</span>
              </div>
              <ProgressBar value={run?.progress ?? 0} tone={failed ? "seed" : "accent"} />
              {failed && (
                <p className="rounded-lg border border-seed/40 bg-seed/5 px-3 py-2 font-mono text-xs text-seed">
                  {run?.error}
                </p>
      )}
              <div className="flex justify-end gap-2">
                <Button variant="ghost" onClick={onClose}>
                  {done || failed ? "Close" : "Keep scanning in background"}
                </Button>
                {done && (
                  <Link href={`/repos/${created.repo.id}`} onClick={onClose}>
                    <Button variant="primary">Open repository</Button>
                  </Link>
      )}
              </div>
            </div>
      )}
        </Modal>
      )}
    </AnimatePresence>
  );
}

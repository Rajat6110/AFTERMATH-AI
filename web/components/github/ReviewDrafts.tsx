"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Github } from "@/components/ui/GithubMark";
import { Button, Pill, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useState } from "react";

interface Draft {
  id: number;
  path: string;
  line: number;
  body: string;
  status: "draft" | "posted" | "failed";
  url: string | null;
  error: string | null;
}

function DraftCard({ d, refresh }: { d: Draft; refresh: () => void }) {
  const [body, setBody] = useState(d.body);
  const dirty = body !== d.body;
  const save = useMutation({ mutationFn: () => api.patch(`/api/review-drafts/${d.id}`, { body }), onSuccess: refresh });
  const post = useMutation({
    mutationFn: async () => {
      if (dirty) await api.patch(`/api/review-drafts/${d.id}`, { body });
      return api.post(`/api/review-drafts/${d.id}/post`);
    },
    onSuccess: refresh,
  });
  const discard = useMutation({ mutationFn: () => api.del(`/api/review-drafts/${d.id}`), onSuccess: refresh });
  const posted = d.status === "posted";
  return (
    <li className="rounded-lg border border-line bg-bg p-3" data-testid="review-draft">
      <p className="flex items-center gap-2 font-mono text-[12px] text-muted">
        {d.path}:{d.line}
        {posted ? <Pill tone="ok">posted</Pill> : d.status === "failed" ? <Pill tone="seed">not posted</Pill> : <Pill tone="muted">draft</Pill>}
        {d.url && (
          <a href={d.url} target="_blank" rel="noreferrer" className="ml-auto font-sans text-accent hover:underline">
            View on GitHub
          </a>
        )}
      </p>
      <textarea
        value={body}
        onChange={(e) => setBody(e.target.value)}
        disabled={posted}
        aria-label={`Comment on ${d.path} line ${d.line}`}
        className="mt-2 h-32 w-full resize-y rounded-md border border-line-strong bg-panel p-2 text-[12.5px] leading-relaxed text-ink disabled:opacity-70"
      />
      {d.error && <p className="mt-1 text-[12px] text-seed">{d.error}</p>}
      {(post.error || save.error) && <p className="mt-1 text-[12px] text-seed">{((post.error || save.error) as Error).message}</p>}
      {!posted && (
        <div className="mt-2 flex items-center gap-2">
          <Button size="sm" variant="primary" onClick={() => post.mutate()} disabled={post.isPending}>
            {post.isPending ? <Spinner /> : <Github size={13} />} Post to pull request
          </Button>
          {dirty && (
            <Button size="sm" onClick={() => save.mutate()} disabled={save.isPending}>
              Save draft
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={() => discard.mutate()}>
            Discard
          </Button>
        </div>
      )}
    </li>
  );
}

/** Pull request comments drafted from this investigation's findings. Each is posted only on a click. */
export function ReviewDrafts({ investigationId, prNumber }: { investigationId: number; prNumber: number }) {
  const qc = useQueryClient();
  const key = ["review-drafts", investigationId];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<Draft[]>(`/api/investigations/${investigationId}/review-drafts`) });
  const refresh = () => qc.invalidateQueries({ queryKey: key });
  const make = useMutation({ mutationFn: () => api.post<Draft[]>(`/api/investigations/${investigationId}/review-drafts`), onSuccess: (d) => qc.setQueryData(key, d) });
  return (
    <section className="rounded-xl border border-line bg-panel p-5 print:hidden" aria-label="Pull request comments">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-[15px] font-semibold text-ink">Comments for pull request #{prNumber}</h2>
        <Button size="sm" onClick={() => make.mutate()} disabled={make.isPending}>
          {make.isPending && <Spinner />} {q.data?.length ? "Draft again from findings" : "Draft comments from findings"}
        </Button>
      </div>
      <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
        Each finding becomes a line comment on the change that causes it. Nothing is posted until you click Post, and only if the
        repository allows review comments.
      </p>
      {make.isError && <p className="mt-2 text-[12px] text-seed">{(make.error as Error).message}</p>}
      {q.data && q.data.length > 0 && (
        <ul className="mt-3 space-y-3">
          {q.data.map((d) => (
            <DraftCard key={`${d.id}-${d.status}`} d={d} refresh={refresh} />
          ))}
        </ul>
      )}
      {q.data && q.data.length === 0 && make.isSuccess && (
        <p className="mt-3 text-[12.5px] text-faint">No finding cites a line inside this pull request&apos;s diff, so there is nothing to comment on.</p>
      )}
    </section>
  );
}

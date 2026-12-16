"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import { Github as GithubMark } from "@/components/ui/GithubMark";
import { Button, Card, Pill, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";

export interface GitHubStatus {
  app_configured: boolean;
  app_source: "environment" | "saved" | null;
  app_slug: string | null;
  app_url: string | null;
  install_url: string | null;
  webhook_secret_configured: boolean;
  token_configured: boolean;
  oauth_configured: boolean;
  allowed_github_users: string[];
  webhook_url: string;
  public_url: string;
}

/** Posts GitHub's App manifest from the browser: GitHub then asks the person to confirm. */
async function createApp(org: string) {
  const form = await api.get<{ action: string; manifest: string }>(
    `/api/github/manifest${org ? `?org=${encodeURIComponent(org)}` : ""}`,
  );
  const el = document.createElement("form");
  el.method = "POST";
  el.action = form.action;
  const input = document.createElement("input");
  input.type = "hidden";
  input.name = "manifest";
  input.value = form.manifest;
  el.appendChild(input);
  document.body.appendChild(el);
  el.submit();
}

function Step({ n, done, title, children }: { n: number; done: boolean; title: string; children: React.ReactNode }) {
  return (
    <li className="flex gap-3">
      <span
        className={
          done
            ? "grid h-6 w-6 shrink-0 place-items-center rounded-full bg-ok/15 text-ok"
            : "grid h-6 w-6 shrink-0 place-items-center rounded-full border border-line-strong text-[12px] text-muted"
        }
      >
        {done ? <Check size={13} /> : n}
      </span>
      <div className="min-w-0 flex-1 pb-1">
        <p className={done ? "text-[14px] text-muted" : "text-[14px] text-ink"}>{title}</p>
        {children && <div className="mt-1.5 text-[13px] leading-relaxed text-muted">{children}</div>}
      </div>
    </li>
  );
}

/** Settings → GitHub: connect pull requests by creating a GitHub App in two clicks. */
export function GitHubAppCard({ tokenConfigured }: { tokenConfigured: boolean }) {
  const qc = useQueryClient();
  const gh = useQuery({ queryKey: ["github-status"], queryFn: () => api.get<GitHubStatus>("/api/github/status") });
  const [org, setOrg] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    const flag = new URLSearchParams(window.location.search).get("github");
    if (flag === "created") setNotice("GitHub App created. Install it on the repositories Aftermath should watch.");
    if (flag === "installed") setNotice("GitHub App installed. Pull requests on those repositories are analysed from now on.");
  }, []);
  const forget = useMutation({
    mutationFn: () => api.del<GitHubStatus>("/api/github/app"),
    onSuccess: (d) => qc.setQueryData(["github-status"], d),
  });
  const s = gh.data;

  return (
    <Card title="GitHub" className="lg:col-span-2" subtitle="Pull request analysis, check runs, review comments and GitHub sign-in">
      <div id="github" className="grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" data-testid="github-card">
        <div>
          {notice && (
            <p className="mb-4 rounded-xl border border-ok/30 bg-ok/5 px-3 py-2 text-[13px] text-ok" role="status">
              {notice}
            </p>
          )}
          <ol className="space-y-4">
            <Step n={1} done={!!s?.app_configured} title="Create the Aftermath GitHub App">
              {!s?.app_configured && (
                <>
                  <p>
                    GitHub creates it with the right permissions and points its webhook here. You confirm on GitHub, then
                    come back automatically.
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <input
                      value={org}
                      onChange={(e) => setOrg(e.target.value.trim())}
                      placeholder="Organization (optional)"
                      aria-label="Create the App in this GitHub organization"
                      className="h-9 w-56 rounded-[10px] border border-line-strong bg-panel-2 px-3 text-[13px] text-ink placeholder:text-faint focus:border-accent/60 focus:outline-none"
                    />
                    <Button
                      variant="primary"
                      disabled={busy}
                      onClick={async () => {
                        setBusy(true);
                        setError(null);
                        try {
                          await createApp(org);
                        } catch (e) {
                          setError((e as Error).message);
                          setBusy(false);
                        }
                      }}
                    >
                      <GithubMark size={15} /> Create GitHub App
                    </Button>
                  </div>
                  {error && <p className="mt-2 text-seed">{error}</p>}
                </>
              )}
              {s?.app_configured && s.app_source === "environment" && <p>Set from the server environment.</p>}
            </Step>
            <Step n={2} done={false} title="Install it on your repositories">
              {s?.install_url ? (
                <>
                  <p>Choose which repositories it may see. Private ones can then be connected and scanned too.</p>
                  <a
                    href={s.install_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-flex items-center gap-1.5 text-accent hover:underline"
                  >
                    Install on GitHub <ExternalLink size={13} />
                  </a>
                </>
              ) : (
                <p>After step 1.</p>
              )}
            </Step>
            <Step n={3} done={false} title="Choose what Aftermath may write">
              <p>
                On each repository page, turn on check runs and review comments. Nothing is written to GitHub until you do.
              </p>
            </Step>
          </ol>
        </div>
        <div>
          <StatRow
            label="GitHub App"
            value={
              s?.app_configured ? (
                <Pill tone="ok">{s.app_slug ?? (s.app_source === "environment" ? "from environment" : "connected")}</Pill>
              ) : (
                <Pill tone="muted">not connected</Pill>
              )
            }
          />
          <StatRow
            label="Pull request webhooks"
            value={s?.webhook_secret_configured ? <Pill tone="ok">on</Pill> : <Pill tone="muted">off</Pill>}
          />
          <StatRow
            label="Sign in with GitHub"
            value={s?.oauth_configured ? <Pill tone="ok">on</Pill> : <Pill tone="muted">off</Pill>}
            hint={s?.oauth_configured && s.allowed_github_users.length ? `for ${s.allowed_github_users.join(", ")}` : undefined}
          />
          <StatRow
            label="Personal access token"
            value={tokenConfigured ? <Pill tone="ok">configured</Pill> : <Pill tone="muted">not set</Pill>}
          />
          <p className="mt-3 text-[12.5px] leading-relaxed text-muted">
            Webhooks arrive at <code className="text-ink">{s?.webhook_url}</code>. On a free host that sleeps, the first
            delivery after a quiet spell can time out; use Redeliver in the App&apos;s Advanced settings on GitHub.
          </p>
          {s?.app_configured && (
            <div className="mt-4 flex flex-wrap gap-2">
              {s.app_url && (
                <a href={s.app_url} target="_blank" rel="noreferrer">
                  <Button size="sm">
                    App on GitHub <ExternalLink size={13} />
                  </Button>
                </a>
              )}
              {s.app_source === "saved" && (
                <Button
                  size="sm"
                  variant="danger"
                  disabled={forget.isPending}
                  onClick={() => {
                    if (window.confirm("Disconnect the GitHub App? Delete it on GitHub too, from its settings page.")) forget.mutate();
                  }}
                >
                  Disconnect
                </Button>
              )}
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}

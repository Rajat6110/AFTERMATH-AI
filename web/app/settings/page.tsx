"use client";

import { useQuery } from "@tanstack/react-query";
import { Settings } from "lucide-react";
import { AiProvidersCard } from "@/components/investigations/AiProvidersCard";
import { Card, PageHeader, Pill, StatRow } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { bytes } from "@/lib/format";

interface SettingsView {
  allowed_git_hosts: string[];
  allow_local_repos: boolean;
  github_token_configured: boolean;
  job_backend: string;
  clone_depth: number;
  max_file_bytes: number;
  max_files: number;
  languages: { language: string; extensions: string[]; parser: string; features: string[] }[];
  exclusions: { secret_patterns: string[]; vendored_dirs: string[]; generated_patterns: string[] };
}

function Patterns({ items }: { items: string[] }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((p) => (
        <code key={p} className="rounded border border-line bg-panel-2 px-1.5 py-0.5 text-[11.5px] text-muted">
          {p}
        </code>
      ))}
    </div>
  );
}

export default function SettingsPage() {
  const { data } = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsView>("/api/settings") });
  const gh = useQuery({
    queryKey: ["github-status"],
    queryFn: () =>
      api.get<{ app_configured: boolean; webhook_secret_configured: boolean; webhook_url: string }>("/api/github/status"),
  });
  return (
    <>
      <PageHeader
        section="System"
        icon={<Settings size={26} />}
        title="Settings"
        description="How this server connects to GitHub and to AI providers, and what it refuses to read. These values come from server environment variables."
      />
      {data && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card title="GitHub">
            <StatRow
              label="Access token"
              value={
                data.github_token_configured ? (
                  <Pill tone="ok">configured</Pill>
                ) : (
                  <Pill tone="muted">not set</Pill>
                )
              }
            />
            <StatRow
              label="GitHub App"
              value={gh.data?.app_configured ? <Pill tone="ok">configured</Pill> : <Pill tone="muted">not set</Pill>}
            />
            <StatRow
              label="Pull request webhooks"
              value={gh.data?.webhook_secret_configured ? <Pill tone="ok">on</Pill> : <Pill tone="muted">off</Pill>}
              hint={gh.data?.webhook_secret_configured ? gh.data.webhook_url : undefined}
            />
            <StatRow label="Allowed hosts" value={data.allowed_git_hosts.join(", ")} />
            <StatRow label="Local repositories" value={data.allow_local_repos ? "allowed (dev)" : "blocked"} />
            <p className="mt-3 text-xs leading-relaxed text-muted">
              Public repositories work without a token. For private ones, set{" "}
              <code className="text-ink">AFTERMATH_GITHUB_TOKEN</code> to a fine-grained token with
              read-only Contents and Metadata access on only the repositories you want analysed.
            </p>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              For pull request check runs and review comments, create a GitHub App with Checks and Pull requests write access,
              subscribe it to Pull request, Push and Installation events, and set{" "}
              <code className="text-ink">AFTERMATH_GITHUB_APP_ID</code>,{" "}
              <code className="text-ink">AFTERMATH_GITHUB_APP_PRIVATE_KEY</code> and{" "}
              <code className="text-ink">AFTERMATH_GITHUB_WEBHOOK_SECRET</code>. Each repository then chooses which writes to allow.
            </p>
          </Card>
          <Card title="Ingestion">
            <StatRow label="Job runner" value={data.job_backend} />
            <StatRow label="History depth" value={`${data.clone_depth} commits`} />
            <StatRow label="Largest file read" value={bytes(data.max_file_bytes)} />
            <StatRow label="File limit" value={data.max_files.toLocaleString()} />
          </Card>
          <Card title="Never read" subtitle="Files matching these look like secrets">
            <Patterns items={data.exclusions.secret_patterns} />
          </Card>
          <Card title="Skipped" subtitle="Vendored folders and generated files">
            <Patterns items={[...data.exclusions.vendored_dirs.map((d) => `${d}/`), ...data.exclusions.generated_patterns]} />
          </Card>
          <Card title="Language support" subtitle="Files in other languages are listed and browsable, but not analysed" className="lg:col-span-2">
            <div className="grid gap-4 md:grid-cols-3" data-testid="language-support">
              {data.languages.map((l) => (
                <div key={l.language}>
                  <p className="flex items-baseline justify-between text-[14px] text-ink">
                    {l.language} <span className="text-[11.5px] text-faint">{l.parser}</span>
                  </p>
                  <p className="mt-0.5 font-mono text-[11.5px] text-muted">{l.extensions.join(" ")}</p>
                  <ul className="mt-2 space-y-0.5 text-[12.5px] text-muted">
                    {l.features.map((f) => (
                      <li key={f}>{f}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </Card>
          <AiProvidersCard />
        </div>
      )}
    </>
  );
}

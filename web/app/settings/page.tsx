"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Settings } from "lucide-react";
import { useState } from "react";
import { GitHubAppCard } from "@/components/github/GitHubAppCard";
import { AiProvidersCard } from "@/components/investigations/AiProvidersCard";
import { YourAiKeyCard } from "@/components/investigations/YourAiKeyCard";
import { Button, Card, PageHeader, Spinner, StatRow } from "@/components/ui/primitives";
import { useMe } from "@/lib/hooks";
import { api } from "@/lib/api";
import { bytes } from "@/lib/format";

interface Limits {
  repositories: number;
  files_per_repository: number;
  repository_mb: number;
  analyses_per_day: number;
  investigations_per_day: number;
  shared_ai_per_day: number;
}

interface SettingsView {
  admin: boolean;
  limits: Limits | null;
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

function AccountCard({ limits }: { limits: Limits }) {
  const me = useMe().data;
  const [confirm, setConfirm] = useState("");
  const del = useMutation({
    mutationFn: () => api.del("/api/me"),
    onSuccess: () => window.location.assign("/login"),
  });
  const email = me?.account?.email ?? me?.user ?? "";
  return (
    <Card title="Your account" subtitle="What each account can use on this server">
      <StatRow label="Signed in as" value={me?.user?.replace(/^github:/, "")} />
      <StatRow label="Repositories" value={`up to ${limits.repositories}`} />
      <StatRow label="Repository size" value={`${limits.repository_mb} MB, ${limits.files_per_repository.toLocaleString()} files`} />
      <StatRow label="Change analyses" value={`${limits.analyses_per_day} a day`} />
      <StatRow label="AI investigations" value={`${limits.investigations_per_day} a day, with your key`} />
      <details className="mt-4 text-[13px] text-muted">
        <summary className="cursor-pointer text-faint hover:text-ink">Delete account</summary>
        <p className="mt-2 leading-relaxed">
          Deletes your account, your repositories and everything Aftermath made from them. Type{" "}
          <span className="text-ink">{email}</span> to confirm.
        </p>
        <input
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          aria-label="Type your email to confirm"
          className="mt-2 h-9 w-full rounded-lg border border-line-strong bg-panel-2 px-2 text-[13px] text-ink"
        />
        <Button className="mt-2" disabled={confirm.trim().toLowerCase() !== email.toLowerCase() || del.isPending} onClick={() => del.mutate()}>
          {del.isPending && <Spinner />} Delete my account
        </Button>
        {del.isError && <p className="mt-2 text-seed">{(del.error as Error).message}</p>}
      </details>
    </Card>
  );
}

export default function SettingsPage() {
  const { data } = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsView>("/api/settings") });
  const admin = data?.admin ?? true;
  return (
    <>
      <PageHeader
        section="System"
        icon={<Settings size={26} />}
        title="Settings"
        description={
          admin
            ? "How this server connects to GitHub and to AI providers, and what it refuses to read."
            : "Your AI key, your account's limits, and what Aftermath refuses to read."
        }
      />
      {data && (
        <div className="grid gap-5 lg:grid-cols-2">
          {admin ? <GitHubAppCard tokenConfigured={data.github_token_configured} /> : <YourAiKeyCard />}
          {!admin && data.limits && <AccountCard limits={data.limits} />}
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
          {admin && <AiProvidersCard />}
        </div>
      )}
    </>
  );
}

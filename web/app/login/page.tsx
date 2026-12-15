"use client";

import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Github } from "@/components/ui/GithubMark";
import { Button, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";

type Me = { enabled: boolean; user: string | null; methods: { password: boolean; github: boolean } };

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <Login />
    </Suspense>
  );
}

function Login() {
  const params = useSearchParams();
  const raw = params.get("next") ?? "/";
  const next = raw.startsWith("/") && !raw.startsWith("//") ? raw : "/";
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/auth/me") });
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/auth/login", { password });
      window.location.assign(next);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  const m = me.data;
  return (
    <div className="grid min-h-screen place-items-center px-6">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-lg border border-accent/40 bg-accent/10">
            <span className="h-2.5 w-2.5 rounded-full border-2 border-accent" />
          </span>
          <div>
            <p className="text-[15px] font-semibold tracking-[0.08em] text-ink">AFTERMATH</p>
            <p className="text-[12.5px] text-muted">Change impact intelligence</p>
          </div>
        </div>
        <h1 className="text-[22px] font-semibold text-ink">Sign in</h1>
        {m && !m.enabled && (
          <p className="mt-3 text-[13.5px] leading-relaxed text-muted">
            Sign-in is not turned on for this server, so everyone who can reach it has access.{" "}
            <a href="/" className="text-accent hover:underline">
              Continue
            </a>
          </p>
        )}
        {m?.methods.github && (
          <a href={`/api/auth/github/start?next=${encodeURIComponent(next)}`} className="mt-5 block">
            <Button className="w-full">
              <Github size={15} /> Sign in with GitHub
            </Button>
          </a>
        )}
        {m?.methods.password && (
          <form onSubmit={submit} className="mt-5 space-y-3">
            <label className="block text-[12.5px] text-muted">
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoFocus
                autoComplete="current-password"
                className="mt-1 h-10 w-full rounded-lg border border-line-strong bg-panel-2 px-3 text-[14px] text-ink focus:border-accent/60 focus:outline-none"
              />
            </label>
            {error && (
              <p role="alert" className="text-[13px] text-seed">
                {error}
              </p>
            )}
            <Button type="submit" variant="primary" className="w-full" disabled={busy || !password}>
              {busy && <Spinner />} Sign in
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Github } from "@/components/ui/GithubMark";
import { Button, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { LogoMark } from "@/components/shell/Logo";
import { Shockwave } from "@/components/shell/Shockwave";
import { motion } from "motion/react";

import type { Me } from "@/lib/types";

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <Login />
    </Suspense>
  );
}

type Mode = "signin" | "signup" | "owner";

function Field({
  label,
  hint,
  ...props
}: { label: string; hint?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block text-[13px] text-muted">
      {label}
      <input
        {...props}
        className="mt-1.5 h-11 w-full rounded-[10px] border border-line-strong bg-panel-2 px-3 text-[15px] text-ink focus:border-accent/60 focus:outline-none"
      />
      {hint && <span className="mt-1 block text-[12px] text-faint">{hint}</span>}
    </label>
  );
}

function Login() {
  const params = useSearchParams();
  const raw = params.get("next") ?? "/";
  const next = raw.startsWith("/") && !raw.startsWith("//") ? raw : "/";
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/auth/me") });
  const [chosen, setMode] = useState<Mode | null>(params.get("mode") === "signup" ? "signup" : null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const signupOn = !!me.data?.methods.signup;
  const mode: Mode = chosen ?? (signupOn ? "signin" : "owner");

  function choose(m: Mode) {
    setMode(m);
    setError(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "signup") await api.post("/api/auth/signup", { email, password });
      else if (mode === "signin") await api.post("/api/auth/login", { email, password });
      else await api.post("/api/auth/login", { password });
      window.location.assign(next);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  const m = me.data;
  return (
    <div className="grid min-h-screen bg-black lg:grid-cols-[minmax(0,1.35fr)_minmax(420px,0.65fr)]">
      {/* The change and its aftermath: rings travel out and light up the code they reach. */}
      <section className="relative min-h-[46vh] overflow-hidden border-b border-line lg:min-h-screen lg:border-r lg:border-b-0">
        <Shockwave mode="ambient" center={[0.42, 0.42]} className="absolute inset-0 h-full w-full" />
        <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_top,#000_8%,transparent_55%)]" />
        <div className="absolute inset-x-0 bottom-0 p-7 sm:p-12">
          <motion.h1
            className="font-display max-w-[16ch] text-[34px] leading-[1.02] font-bold text-ink sm:text-[52px] xl:text-[60px]"
            initial={{ opacity: 0, y: 18, filter: "blur(8px)" }}
            animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
            transition={{ duration: 1, ease: [0.16, 1, 0.3, 1], delay: 0.15 }}
          >
            See what a change can reach before it ships.
          </motion.h1>
          <motion.p
            className="mt-5 max-w-[56ch] text-[15px] leading-relaxed text-muted sm:text-[16px]"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1], delay: 0.45 }}
          >
            Aftermath maps every import and call in a repository, then traces each commit, branch or pull request to
            the code it can break, and shows the line that links them.
          </motion.p>
        </div>
      </section>

      <section className="flex items-center justify-center px-6 py-12 sm:px-10">
        <motion.div
          className="w-full max-w-sm"
          initial={{ opacity: 0, x: 16 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1], delay: 0.3 }}
        >
          <div className="mb-10 flex items-center gap-3">
            <LogoMark size={44} />
            <div>
              <p className="font-display text-[18px] font-bold text-ink">Aftermath</p>
              <p className="text-[13px] text-muted">What a change can reach</p>
            </div>
          </div>
          {signupOn && mode !== "owner" ? (
            <div className="flex gap-1 rounded-[11px] border border-line bg-panel-2 p-1" role="tablist" aria-label="Sign in or create an account">
              {(
                [
                  ["signin", "Sign in"],
                  ["signup", "Create account"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  role="tab"
                  aria-selected={mode === id}
                  onClick={() => choose(id)}
                  className={`h-9 flex-1 rounded-lg text-[13.5px] transition-colors ${
                    mode === id ? "bg-white/[0.09] text-ink ring-1 ring-white/15" : "text-faint hover:text-ink"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          ) : (
            <h2 className="text-[22px] font-semibold text-ink">{mode === "owner" && signupOn ? "Owner sign-in" : "Sign in"}</h2>
          )}
          {mode === "signup" && (
            <p className="mt-4 text-[13.5px] leading-relaxed text-muted">
              Connect up to three public GitHub repositories and trace their changes. Your repositories and runs are
              visible only to you. AI investigations use your own provider key.
            </p>
          )}
          {m && !m.enabled && (
            <p className="mt-3 text-[13.5px] leading-relaxed text-muted">
              Sign-in is not turned on for this server, so everyone who can reach it has access.{" "}
              <a href="/" className="text-accent hover:underline">
                Continue
              </a>
            </p>
          )}
          {!m && me.isLoading && (
            <p className="mt-3 flex items-center gap-2 text-[13.5px] text-muted">
              <Spinner /> Waking the server. On the free tier this can take up to a minute.
            </p>
          )}
          {m?.methods.github && mode !== "owner" && (
            <>
              <a href={`/api/auth/github/start?next=${encodeURIComponent(next)}`} className="mt-6 block">
                <Button className="h-10 w-full">
                  <Github size={15} /> {mode === "signup" ? "Continue with GitHub" : "Sign in with GitHub"}
                </Button>
              </a>
              {(signupOn || m.methods.password) && (
                <p className="my-4 text-center text-[12px] text-faint">{signupOn ? "or with your email" : "or with the password"}</p>
              )}
            </>
          )}
          {m && (mode !== "owner" ? signupOn : m.methods.password) && (
            <form onSubmit={submit} className={m.methods.github && mode !== "owner" ? "space-y-3" : "mt-6 space-y-3"}>
              {mode !== "owner" && (
                <Field
                  label="Email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="email"
                  autoFocus
                  required
                />
              )}
              <Field
                label="Password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoFocus={mode === "owner"}
                autoComplete={mode === "signup" ? "new-password" : "current-password"}
                minLength={mode === "signup" ? 10 : undefined}
                hint={mode === "signup" ? "At least 10 characters." : undefined}
                required
              />
              {error && (
                <p role="alert" className="text-[13px] text-seed">
                  {error}
                </p>
              )}
              <Button
                type="submit"
                variant="primary"
                className="h-11 w-full"
                disabled={busy || !password || (mode !== "owner" && !email)}
              >
                {busy && <Spinner />} {mode === "signup" ? "Create account" : "Sign in"}
              </Button>
            </form>
          )}
          {m && signupOn && m.methods.password && (
            <p className="mt-6 text-center text-[12.5px] text-faint">
              {mode === "owner" ? (
                <button onClick={() => choose("signin")} className="hover:text-ink">
                  Back to account sign-in
                </button>
              ) : (
                <button onClick={() => choose("owner")} className="hover:text-ink" data-testid="owner-sign-in">
                  Run this server? Sign in with the owner password
                </button>
              )}
            </p>
          )}
        </motion.div>
      </section>
    </div>
  );
}

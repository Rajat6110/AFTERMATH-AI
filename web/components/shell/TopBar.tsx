"use client";

import { KeyRound, LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { api } from "@/lib/api";
import { useHealth, useMe } from "@/lib/hooks";
import { useEffect, useRef, useState } from "react";
import { MobileNav } from "./MobileNav";

function Account() {
  const me = useMe().data;
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, []);
  if (!me?.enabled || !me.user) return null;
  const admin = !!me.account?.is_admin;
  const name = me.user.replace(/^github:/, "");
  return (
    <div className="relative ml-1 border-l border-line pl-3" ref={ref}>
      <button
        onClick={() => setOpen(!open)}
        aria-haspopup="menu"
        aria-expanded={open}
        data-testid="account-menu"
        className="flex max-w-[220px] items-center gap-2 rounded-full py-1 pr-1 text-[13px] text-muted transition-colors hover:text-ink"
      >
        <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full border border-line-strong bg-panel-2 text-[11px] font-semibold text-ink uppercase">
          {name.slice(0, 1)}
        </span>
        <span className="hidden truncate sm:inline">{name}</span>
        {admin && (
          <span className="hidden rounded-full border border-accent/40 px-1.5 text-[10.5px] text-accent sm:inline" data-testid="owner-badge">
            Owner
          </span>
        )}
      </button>
      {open && (
        <div
          role="menu"
          className="absolute top-full right-0 z-40 mt-2 w-64 rounded-xl border border-line-strong bg-panel p-1.5 shadow-2xl shadow-black/60"
        >
          <div className="px-3 py-2.5">
            <p className="truncate text-[13.5px] text-ink">{name}</p>
            <p className="mt-0.5 text-[12px] text-faint">
              {admin ? "Owner of this server: sees every repository and uses the server's AI keys" : "Your repositories and runs are visible only to you"}
            </p>
          </div>
          <div className="my-1 h-px bg-line" />
          <Link
            href="/settings"
            role="menuitem"
            onClick={() => setOpen(false)}
            className="flex items-center gap-2 rounded-lg px-3 py-2 text-[13px] text-muted hover:bg-panel-2 hover:text-ink"
          >
            <KeyRound size={14} /> {admin ? "Settings" : "Your AI key and account"}
          </Link>
          <button
            role="menuitem"
            onClick={async () => {
              await api.post("/api/auth/logout");
              window.location.assign("/login");
            }}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[13px] text-muted hover:bg-panel-2 hover:text-ink"
          >
            <LogOut size={14} /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}

const PAGES: [string, string][] = [
  ["/explorer", "Explorer"],
  ["/changes", "Changes"],
  ["/investigations", "Investigations"],
  ["/tests", "Tests"],
  ["/agents", "Agents"],
  ["/metrics", "Metrics"],
  ["/audit", "Audit log"],
  ["/settings", "Settings"],
  ["/repos", "Repositories"],
];

/** Where you are, then whether the API answers. */
export function TopBar() {
  const { data, isError, isLoading } = useHealth();
  const path = usePathname();
  const page = PAGES.find(([p]) => path.startsWith(p))?.[1];
  const up = !!data && !isError;
  const nominal = up && data.status === "nominal";
  const status = isLoading ? "Connecting" : nominal ? "All systems normal" : up ? "Degraded" : "API unreachable";
  const tone = isLoading ? "bg-faint" : nominal ? "bg-ok" : "bg-seed";
  return (
    <header className="app-chrome sticky top-0 z-20 flex h-14 items-center justify-between border-b border-line bg-black/70 px-6 backdrop-blur-xl backdrop-saturate-150 md:px-8">
      <div className="flex items-center gap-3">
        <MobileNav />
        <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-[13px]">
          <Link href="/" className="hidden text-muted transition-colors hover:text-ink sm:inline">
            Overview
          </Link>
          {page && (
            <>
              <span className="hidden text-faint sm:inline">/</span>
              <span className="text-ink">{page}</span>
            </>
          )}
        </nav>
      </div>
      <div className="flex items-center gap-3">
        <span className="flex items-center gap-2 rounded-full border border-line px-3 py-1 text-[12.5px] whitespace-nowrap text-muted" role="status">
          <span className={`h-2 w-2 rounded-full ${tone} ${nominal ? "live-dot" : ""}`} />
          {status}
        </span>
        <Account />
      </div>
    </header>
  );
}

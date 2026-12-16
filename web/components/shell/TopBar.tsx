"use client";

import { useQuery } from "@tanstack/react-query";
import { LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { api } from "@/lib/api";
import { useHealth } from "@/lib/hooks";
import { MobileNav } from "./MobileNav";

function Account() {
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<{ enabled: boolean; user: string | null }>("/api/auth/me"),
    staleTime: 60_000,
  });
  if (!me.data?.enabled || !me.data.user) return null;
  return (
    <span className="ml-1 flex items-center gap-2 border-l border-line pl-3 text-[13px] text-muted">
      {me.data.user.replace(/^github:/, "")}
      <button
        onClick={async () => {
          await api.post("/api/auth/logout");
          window.location.assign("/login");
        }}
        aria-label="Sign out"
        title="Sign out"
        className="text-faint hover:text-ink"
      >
        <LogOut size={14} />
      </button>
    </span>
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

"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, LogOut, Radio, ShieldAlert, ShieldCheck } from "lucide-react";
import { Pill } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useHealth } from "@/lib/hooks";

function Account() {
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<{ enabled: boolean; user: string | null }>("/api/auth/me"),
    staleTime: 60_000,
  });
  if (!me.data?.enabled || !me.data.user) return null;
  return (
    <span className="ml-2 flex items-center gap-2 border-l border-line pl-3 text-[12.5px] text-muted">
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

export function TopBar() {
  const { data, isError, isLoading } = useHealth();
  const up = !!data && !isError;
  const nominal = up && data.status === "nominal";
  return (
    <header className="app-chrome sticky top-0 z-20 flex h-14 items-center justify-between border-b border-line bg-bg/90 px-6 backdrop-blur md:px-8">
      <div className="flex items-center gap-2.5 text-[13px] tracking-[0.12em] text-muted">
        <Radio size={15} className="text-accent" />
        CONTROL PLANE
      </div>
      <div className="flex items-center gap-2">
        <Pill tone={up ? "accent" : "muted"} icon={<Activity size={12} />}>
          {isLoading ? "connecting" : up ? "live" : "offline"}
        </Pill>
        <Pill
          tone={nominal ? "accent" : isLoading ? "muted" : "seed"}
          dot
          pulse={nominal}
          icon={nominal ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}
        >
          {nominal ? "system nominal" : isLoading ? "checking" : "api unreachable"}
        </Pill>
        <Account />
      </div>
    </header>
  );
}

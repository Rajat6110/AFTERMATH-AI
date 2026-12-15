"use client";

import { Activity, Radio, ShieldCheck, ShieldAlert } from "lucide-react";
import { Pill } from "@/components/ui/primitives";
import { useHealth } from "@/lib/hooks";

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
      </div>
    </header>
  );
}

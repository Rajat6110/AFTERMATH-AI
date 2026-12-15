"use client";

import clsx from "clsx";
import {
  Activity,
  Bot,
  FlaskConical,
  GitCompareArrows,
  LayoutGrid,
  ScrollText,
  Settings,
  Sparkles,
  Waypoints,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useOverview } from "@/lib/hooks";

type Item = { href: string; label: string; icon: typeof LayoutGrid; phase?: number };

const WORKSPACE: Item[] = [
  { href: "/", label: "Overview", icon: LayoutGrid },
  { href: "/explorer", label: "Explorer", icon: Waypoints },
  { href: "/changes", label: "Changes", icon: GitCompareArrows },
  { href: "/investigations", label: "Investigations", icon: Sparkles },
  { href: "/tests", label: "Tests", icon: FlaskConical },
];

const SYSTEM: Item[] = [
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/metrics", label: "Metrics", icon: Activity },
  { href: "/audit", label: "Audit log", icon: ScrollText },
  { href: "/settings", label: "Settings", icon: Settings },
];

function NavLink({ item, live }: { item: Item; live?: boolean }) {
  const path = usePathname();
  const active =
    item.href === "/" ? path === "/" || path.startsWith("/repos") : path.startsWith(item.href);
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      className={clsx(
        "group flex items-center gap-3 rounded-lg border px-3 py-2 text-[14px] transition-colors",
        active
          ? "border-accent/40 bg-accent/10 text-ink"
          : "border-transparent text-muted hover:bg-panel-2 hover:text-ink",
      )}
    >
      <Icon size={16} className={clsx(active ? "text-accent" : "text-faint group-hover:text-muted")} />
      <span className="flex-1">{item.label}</span>
      {live && <span className="live-dot h-1.5 w-1.5 rounded-full bg-accent" title="Scan running" />}
      {item.phase && !live && (
        <span className="font-mono text-[10px] text-faint" title={`Arrives in phase ${item.phase}`}>
          P{item.phase}
        </span>
      )}
    </Link>
  );
}

export function Sidebar() {
  const { data } = useOverview();
  const scanning = (data?.active_runs ?? 0) > 0;
  return (
    <aside className="app-chrome sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-bg md:flex">
      <Link href="/" className="flex items-center gap-3 border-b border-line px-5 py-5">
        <span className="relative flex h-9 w-9 items-center justify-center rounded-lg border border-accent/40 bg-accent/10">
          <span className="h-3 w-3 rounded-full border-2 border-accent" />
          <span className="absolute h-1 w-1 rounded-full bg-accent" />
        </span>
        <span>
          <span className="block text-[15px] font-semibold tracking-wide text-ink">AFTERMATH</span>
          <span className="block text-[11px] text-muted">Change impact intelligence</span>
        </span>
      </Link>
      <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-5">
        <div>
          <p className="mb-2 px-3 text-[11px] font-medium uppercase tracking-[0.14em] text-faint">
            Workspace
          </p>
          <div className="space-y-0.5">
            {WORKSPACE.map((i) => (
              <NavLink key={i.href} item={i} live={i.href === "/" && scanning} />
            ))}
          </div>
        </div>
        <div>
          <p className="mb-2 px-3 text-[11px] font-medium uppercase tracking-[0.14em] text-faint">
            System
          </p>
          <div className="space-y-0.5">
            {SYSTEM.map((i) => (
              <NavLink key={i.href} item={i} />
            ))}
          </div>
        </div>
      </nav>
      <p className="border-t border-line px-5 py-4 font-mono text-[11px] text-faint">v0.5 · phase 5</p>
    </aside>
  );
}

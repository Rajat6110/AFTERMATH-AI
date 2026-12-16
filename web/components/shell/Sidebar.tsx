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
import { motion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useOverview } from "@/lib/hooks";
import { LogoMark } from "./Logo";

export type Item = { href: string; label: string; icon: typeof LayoutGrid; phase?: number };

export const WORKSPACE: Item[] = [
  { href: "/", label: "Overview", icon: LayoutGrid },
  { href: "/explorer", label: "Explorer", icon: Waypoints },
  { href: "/changes", label: "Changes", icon: GitCompareArrows },
  { href: "/investigations", label: "Investigations", icon: Sparkles },
  { href: "/tests", label: "Tests", icon: FlaskConical },
];

export const SYSTEM: Item[] = [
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
      aria-current={active ? "page" : undefined}
      className={clsx(
        "group relative flex items-center gap-3 rounded-[10px] px-3 py-2 text-[14px] transition-colors duration-200",
        active ? "text-ink" : "text-muted hover:text-ink",
      )}
    >
      {active && (
        // One highlight that glides from item to item as you move between pages.
        <motion.span
          layoutId="nav-active"
          className="absolute inset-0 z-0 rounded-[10px] border border-line-strong bg-panel-2 shadow-[inset_0_1px_0_rgb(255_255_255/0.06)]"
          transition={{ type: "spring", stiffness: 500, damping: 40 }}
        >
          <span className="absolute top-2 bottom-2 left-0 w-[2px] rounded-full bg-accent" />
        </motion.span>
      )}
      {!active && (
        <span className="absolute inset-0 rounded-[10px] bg-panel-2 opacity-0 transition-opacity duration-200 group-hover:opacity-60" />
      )}
      <Icon
        size={16}
        className={clsx(
          "relative z-10 transition-colors duration-200",
          active ? "text-accent" : "text-faint group-hover:text-muted",
        )}
      />
      <span className="relative z-10 flex-1">{item.label}</span>
      {live && <span className="live-dot relative z-10 h-1.5 w-1.5 rounded-full bg-accent" title="Scan running" />}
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
      <Link href="/" className="flex items-center gap-3 px-5 pt-6 pb-5">
        <LogoMark />
        <span>
          <span className="block text-[16px] font-semibold tracking-[-0.02em] text-ink">Aftermath</span>
          <span className="block text-[12px] text-muted">What a change can reach</span>
        </span>
      </Link>
      <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-3">
        <div>
          <p className="mb-1.5 px-3 text-[12px] text-faint">Workspace</p>
          <div className="space-y-0.5">
            {WORKSPACE.map((i) => (
              <NavLink key={i.href} item={i} live={i.href === "/" && scanning} />
            ))}
          </div>
        </div>
        <div>
          <p className="mb-1.5 px-3 text-[12px] text-faint">System</p>
          <div className="space-y-0.5">
            {SYSTEM.map((i) => (
              <NavLink key={i.href} item={i} />
            ))}
          </div>
        </div>
      </nav>
      <p className="border-t border-line px-5 py-4 text-[12px] text-faint">Version 0.5</p>
    </aside>
  );
}

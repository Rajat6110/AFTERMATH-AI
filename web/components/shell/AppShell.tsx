"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Intro } from "./Intro";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

/** The sidebar and top bar around every page except sign-in. */
export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  if (path.startsWith("/login")) return <main className="min-h-screen">{children}</main>;
  return (
    <div className="flex min-h-screen">
      <Intro />
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main className="mx-auto w-full max-w-[1500px] flex-1 px-6 py-8 md:px-8">{children}</main>
      </div>
    </div>
  );
}

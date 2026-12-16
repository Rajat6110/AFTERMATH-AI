"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Lenis from "lenis";
import { MotionConfig } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";

/** Smooth page scrolling. Panels that scroll on their own, and the graph, keep native wheel. */
function useSmoothScroll() {
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const lenis = new Lenis({
      autoRaf: true,
      lerp: 0.14,
      allowNestedScroll: true,
      prevent: (node) => !!(node as HTMLElement).closest?.("[data-lenis-prevent], [role=dialog]"),
    });
    return () => lenis.destroy();
  }, []);
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: false } },
      }),
  );
  useSmoothScroll();
  return (
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="user" transition={{ type: "spring", stiffness: 420, damping: 38, mass: 0.8 }}>
        {children}
      </MotionConfig>
    </QueryClientProvider>
  );
}

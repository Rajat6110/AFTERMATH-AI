"use client";

import clsx from "clsx";
import { Menu, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { SYSTEM, WORKSPACE } from "./Sidebar";

/** Below tablet width the sidebar is hidden; this menu drops down from the top bar instead. */
export function MobileNav() {
  const [open, setOpen] = useState(false);
  const path = usePathname();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  useEffect(() => setOpen(false), [path]);
  const active = (href: string) => (href === "/" ? path === "/" || path.startsWith("/repos") : path.startsWith(href));
  return (
    <div className="md:hidden">
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label={open ? "Close menu" : "Open menu"}
        className="grid h-9 w-9 place-items-center rounded-[10px] border border-line-strong text-muted active:scale-95"
      >
        {open ? <X size={17} /> : <Menu size={17} />}
      </button>
      {/* Rendered into <body>: the top bar's backdrop blur would otherwise confine fixed children. */}
      {mounted &&
        createPortal(
          <AnimatePresence>
            {open && (
              <motion.div
                key="scrim"
                className="fixed inset-x-0 top-14 bottom-0 z-30 bg-black/70"
                onClick={() => setOpen(false)}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.2 }}
              />
            )}
            {open && (
              <motion.nav
                key="menu"
                aria-label="Pages"
                className="fixed inset-x-0 top-14 z-40 border-b border-line bg-black px-4 pt-3 pb-5 shadow-[0_24px_60px_-20px_rgb(0_0_0/0.9)]"
                initial={{ opacity: 0, y: -12 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -8 }}
                transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
              >
                {[WORKSPACE, SYSTEM].map((group, gi) => (
                  <div key={gi} className={clsx("grid grid-cols-2 gap-1.5", gi && "mt-3 border-t border-line pt-3")}>
                    {group.map((item, i) => {
                      const Icon = item.icon;
                      return (
                        <motion.div
                          key={item.href}
                          initial={{ opacity: 0, y: -6 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ delay: 0.03 * (i + gi * 5), duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
                        >
                          <Link
                            href={item.href}
                            className={clsx(
                              "flex items-center gap-2.5 rounded-[10px] px-3 py-2.5 text-[14px]",
                              active(item.href) ? "bg-panel-2 text-ink" : "text-muted",
                            )}
                          >
                            <Icon size={16} className={active(item.href) ? "text-accent" : "text-faint"} />
                            {item.label}
                          </Link>
                        </motion.div>
                      );
                    })}
                  </div>
                ))}
              </motion.nav>
            )}
          </AnimatePresence>,
          document.body,
        )}
    </div>
  );
}

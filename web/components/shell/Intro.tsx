"use client";

import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import { Shockwave } from "./Shockwave";

export const INTRO_KEY = "aftermath.intro";

/** Runs before the first paint: skip the intro if it already played in this browser session. */
export const INTRO_SCRIPT = `try{if(sessionStorage.getItem("${INTRO_KEY}")||matchMedia("(prefers-reduced-motion: reduce)").matches)document.documentElement.classList.add("intro-seen")}catch(e){}`;

/**
 * Once per session: a change goes off in the dark, the ring reaches the stars, the name settles,
 * and the app is revealed. Any key or click skips it.
 */
export function Intro() {
  const [show, setShow] = useState(true);
  const leave = useCallback(() => setShow(false), []);

  useEffect(() => {
    if (document.documentElement.classList.contains("intro-seen")) {
      setShow(false);
      return;
    }
    try {
      sessionStorage.setItem(INTRO_KEY, "1");
    } catch {
      /* private mode: the intro may play again, which is fine */
    }
    const skip = () => setShow(false);
    window.addEventListener("keydown", skip);
    const safety = window.setTimeout(skip, 4200);
    return () => {
      window.removeEventListener("keydown", skip);
      window.clearTimeout(safety);
    };
  }, []);

  return (
    <AnimatePresence>
      {show && (
        <motion.div
          key="intro"
          className="intro-overlay fixed inset-0 z-[100] cursor-pointer overflow-hidden bg-black"
          onClick={leave}
          exit={{ opacity: 0, scale: 1.06, filter: "blur(6px)" }}
          transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
          aria-hidden
        >
          <Shockwave
            mode="burst"
            center={[0.5, 0.44]}
            className="absolute inset-0 h-full w-full"
            onBurstDone={() => window.setTimeout(leave, 450)}
          />
          <div className="absolute inset-x-0 top-[52%] text-center">
            <motion.p
              className="font-display text-[44px] font-bold text-ink sm:text-[64px]"
              initial={{ opacity: 0, letterSpacing: "0.45em", filter: "blur(10px)" }}
              animate={{ opacity: 1, letterSpacing: "-0.01em", filter: "blur(0px)" }}
              transition={{ delay: 0.35, duration: 1.1, ease: [0.16, 1, 0.3, 1] }}
            >
              Aftermath
            </motion.p>
            <motion.p
              className="mt-2 text-[15px] text-muted sm:text-[17px]"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.9, duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
            >
              See what a change can reach before it ships.
            </motion.p>
          </div>
          <span className="absolute right-5 bottom-5 text-[12px] text-faint">Click or press any key to skip</span>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

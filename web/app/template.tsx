"use client";

import { motion } from "motion/react";
import type { ReactNode } from "react";

/**
 * Every page arrives the same way: a short rise out of the dark. Filter and transform are
 * cleared afterwards, since either would trap fixed-position overlays inside this wrapper.
 */
export default function Template({ children }: { children: ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10, filter: "blur(4px)" }}
      animate={{ opacity: 1, y: 0, filter: "blur(0px)", transitionEnd: { filter: "none", transform: "none" } }}
      transition={{ duration: 0.42, ease: [0.16, 1, 0.3, 1] }}
    >
      {children}
    </motion.div>
  );
}

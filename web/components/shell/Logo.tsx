"use client";

import { motion, useReducedMotion } from "motion/react";
import { useState } from "react";

/**
 * The mark: a point and the rings travelling out from it, the shockwave after a change.
 * The rings run once when the app opens and again on hover.
 */
export function LogoMark({ size = 36 }: { size?: number }) {
  const reduce = useReducedMotion();
  const [wave, setWave] = useState(0);
  return (
    <span
      className="relative grid shrink-0 place-items-center rounded-[11px] border border-line-strong bg-panel"
      style={{ width: size, height: size }}
      onMouseEnter={() => setWave((w) => w + 1)}
      aria-hidden
    >
      <svg viewBox="0 0 36 36" width={size - 2} height={size - 2} className="overflow-visible">
        <circle cx="18" cy="18" r="9" fill="none" stroke="var(--color-accent)" strokeOpacity="0.35" strokeWidth="1.2" />
        <circle cx="18" cy="18" r="2.6" fill="var(--color-ink)" />
        {!reduce &&
          [0, 0.35, 0.7].map((delay) => (
            <motion.circle
              key={`${wave}-${delay}`}
              cx="18"
              cy="18"
              fill="none"
              stroke="var(--color-accent)"
              strokeWidth="1.4"
              initial={{ r: 3, opacity: 0.9 }}
              animate={{ r: 16, opacity: 0 }}
              transition={{ duration: 1.6, delay, ease: [0.16, 1, 0.3, 1] }}
            />
          ))}
      </svg>
    </span>
  );
}

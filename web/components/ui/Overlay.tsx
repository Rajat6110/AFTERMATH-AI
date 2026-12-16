"use client";

import clsx from "clsx";
import { motion } from "motion/react";
import type { ReactNode } from "react";

const EASE = [0.16, 1, 0.3, 1] as const;

function Backdrop({ onClose, className, children }: { onClose: () => void; className: string; children: ReactNode }) {
  return (
    <motion.div
      className={clsx("fixed inset-0 z-40 bg-black/60 backdrop-blur-[3px]", className)}
      onClick={onClose}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.25, ease: EASE }}
    >
      {children}
    </motion.div>
  );
}

/** A panel that slides in from the right edge, e.g. source code. Wrap uses in AnimatePresence. */
export function Drawer({ onClose, label, children }: { onClose: () => void; label: string; children: ReactNode }) {
  return (
    <Backdrop onClose={onClose} className="flex justify-end print:hidden">
      <motion.div
        className="flex h-full w-full max-w-3xl flex-col p-3"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-label={label}
        initial={{ x: 48, opacity: 0 }}
        animate={{ x: 0, opacity: 1 }}
        exit={{ x: 32, opacity: 0 }}
        transition={{ duration: 0.38, ease: EASE }}
      >
        {children}
      </motion.div>
    </Backdrop>
  );
}

/** A centred dialog that settles into place. Wrap uses in AnimatePresence. */
export function Modal({
  onClose,
  labelledBy,
  className,
  children,
}: {
  onClose: () => void;
  labelledBy: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Backdrop onClose={onClose} className="z-50 flex items-start justify-center p-4 pt-[12vh]">
      <motion.div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className={clsx("w-full rounded-2xl border border-line-strong bg-panel shadow-[0_40px_120px_-20px_rgb(0_0_0/0.9)]", className)}
        onClick={(e) => e.stopPropagation()}
        initial={{ y: 14, scale: 0.97, opacity: 0 }}
        animate={{ y: 0, scale: 1, opacity: 1 }}
        exit={{ y: 8, scale: 0.98, opacity: 0 }}
        transition={{ duration: 0.32, ease: EASE }}
      >
        {children}
      </motion.div>
    </Backdrop>
  );
}

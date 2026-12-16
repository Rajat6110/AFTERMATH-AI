"use client";

import { useEffect, useRef } from "react";

/**
 * A change and its aftermath, drawn: a point of light (the change) sends rings out through a
 * spiral field of stars (the code). A star the ring reaches flares ember, then settles back to
 * starlight.
 *
 * - "ambient": rings keep coming, a few seconds apart, while the field turns slowly.
 * - "burst": one ring sweeps out and the stars switch on as it reaches them (the intro).
 */
export function Shockwave({
  mode = "ambient",
  className,
  center = [0.5, 0.5],
  onBurstDone,
}: {
  mode?: "ambient" | "burst";
  className?: string;
  /** Where the change sits, as fractions of the canvas. */
  center?: [number, number];
  onBurstDone?: () => void;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const done = useRef(onBurstDone);
  done.current = onBurstDone;

  useEffect(() => {
    const canvas = ref.current!;
    const ctx = canvas.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    let w = 0;
    let h = 0;
    let reach = 0; // the radius that covers the whole canvas from the centre
    type Star = { r: number; a: number; size: number; tw: number; ph: number; boost: number; seen: number };
    let stars: Star[] = [];
    let seed = 7;
    const rand = () => {
      seed = (seed * 16807) % 2147483647;
      return seed / 2147483647;
    };

    const layout = () => {
      const rect = canvas.getBoundingClientRect();
      w = rect.width;
      h = rect.height;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const cx = w * center[0];
      const cy = h * center[1];
      reach = Math.max(
        Math.hypot(cx, cy),
        Math.hypot(w - cx, cy),
        Math.hypot(cx, h - cy),
        Math.hypot(w - cx, h - cy),
      );
      seed = 7;
      const count = Math.min(900, Math.round((w * h) / 900));
      stars = Array.from({ length: count }, () => {
        // Denser near the change, strung along two loose spiral arms.
        const rn = Math.pow(rand(), 0.8);
        const arm = rand() < 0.5 ? 0 : Math.PI;
        const a = arm + rn * 4.2 + (rand() - 0.5) * (0.9 - rn * 0.4);
        return { r: rn * reach * 0.95, a, size: 0.4 + Math.pow(rand(), 3) * 1.8, tw: 0.4 + rand() * 1.4, ph: rand() * 6.28, boost: 0, seen: 0 };
      });
    };
    layout();
    const ro = new ResizeObserver(layout);
    ro.observe(canvas);

    const PERIOD = 3800; // ms between rings (ambient)
    const SPEED = mode === "burst" ? reach / 1300 : 0.22; // px per ms
    const start = performance.now();
    let last = start;
    let raf = 0;
    let finished = false;

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(64, now - last);
      last = now;
      const t = Math.max(0, now - start); // the first frame can be stamped just before start
      const cx = w * center[0];
      const cy = h * center[1];
      const spin = reduce ? 0 : t * 0.000018;
      ctx.clearRect(0, 0, w, h);

      // Rings: in burst mode one, after a short gather; in ambient mode, a new one every PERIOD.
      const rings: number[] = [];
      if (mode === "burst") {
        if (t > 260) rings.push((t - 260) * (reach / 1300));
      } else if (!reduce) {
        for (let k = 0; k < 4; k++) {
          const age = ((t % PERIOD) + k * PERIOD) * SPEED;
          if (age < reach * 1.05) rings.push(age);
        }
      }

      // The glow of the change itself.
      const pulse = mode === "burst" ? Math.min(1, t / 260) : 0.75 + 0.25 * Math.sin(t / 600);
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, 90);
      g.addColorStop(0, `rgba(255, 228, 200, ${0.55 * pulse})`);
      g.addColorStop(0.25, `rgba(255, 148, 64, ${0.18 * pulse})`);
      g.addColorStop(1, "rgba(255, 148, 64, 0)");
      ctx.fillStyle = g;
      ctx.fillRect(cx - 90, cy - 90, 180, 180);
      ctx.fillStyle = `rgba(255, 245, 235, ${0.95 * pulse})`;
      ctx.beginPath();
      ctx.arc(cx, cy, 2.6, 0, Math.PI * 2);
      ctx.fill();

      for (const r of rings) {
        const fade = Math.max(0, 1 - r / reach);
        ctx.strokeStyle = `rgba(255, 170, 110, ${0.35 * fade})`;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.strokeStyle = `rgba(255, 148, 64, ${0.08 * fade})`;
        ctx.lineWidth = 14;
        ctx.beginPath();
        ctx.arc(cx, cy, Math.max(0, r - 8), 0, Math.PI * 2);
        ctx.stroke();
      }

      for (const s of stars) {
        for (const r of rings) {
          if (Math.abs(r - s.r) < 10) s.boost = 1;
        }
        if (mode === "burst" && rings.length && rings[0] >= s.r) s.seen = Math.min(1, s.seen + dt / 380);
        s.boost = Math.max(0, s.boost - dt / 1100);
        const a = s.a + spin * (1.4 - s.r / reach);
        const x = cx + Math.cos(a) * s.r;
        const y = cy + Math.sin(a) * s.r * 0.86;
        if (x < -4 || y < -4 || x > w + 4 || y > h + 4) continue;
        const twinkle = reduce ? 0.8 : 0.6 + 0.4 * Math.sin(s.ph + t * 0.001 * s.tw);
        const base = (0.22 + (1 - s.r / reach) * 0.45) * twinkle * (mode === "burst" ? s.seen : 1);
        const b = s.boost;
        const red = Math.round(220 + 35 * b);
        const green = Math.round(228 - 80 * b);
        const blue = Math.round(255 - 191 * b);
        ctx.fillStyle = `rgba(${red}, ${green}, ${blue}, ${Math.min(1, base + b * 0.7)})`;
        ctx.beginPath();
        ctx.arc(x, y, s.size + b * 1.1, 0, Math.PI * 2);
        ctx.fill();
      }

      if (mode === "burst" && !finished && rings.length && rings[0] > reach) {
        finished = true;
        done.current?.();
      }
      if (reduce && mode === "ambient") cancelAnimationFrame(raf); // one still frame is enough
    };
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
    // The canvas is set up once per mode and position.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, center[0], center[1]]);

  return <canvas ref={ref} aria-hidden className={className} />;
}

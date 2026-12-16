"use client";

import Graph from "graphology";
import louvain from "graphology-communities-louvain";
import forceAtlas2 from "graphology-layout-forceatlas2";
import noverlap from "graphology-layout-noverlap";
import { Maximize2, Minus, Pause, Play, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import Sigma, { DEFAULT_STYLES } from "sigma";
import { DEFAULT_EDGE_PRIMITIVES, DEFAULT_NODE_PRIMITIVES } from "sigma/primitives";
import { extremityArrow } from "sigma/rendering";
import { animateNodes } from "sigma/utils";
import { GeistMono } from "geist/font/mono";
import type { GraphNode, GraphView } from "@/lib/types";
import { GRAPH_COLORS } from "./colors";

type NodeAttrs = GraphNode & {
  x: number;
  y: number;
  size: number;
  color: string;
  pinned: boolean;
  /** Louvain community; -1 is the bulge, -3 the halo. */
  community: number;
};

const MOTION_KEY = "aftermath.graph.motion";
/** Radians per millisecond: one full turn of the galaxy takes about eight minutes. */
const ROTATION_SPEED = (2 * Math.PI) / (8 * 60 * 1000);
/** Rotation waits this long after the last pointer or wheel action. */
const IDLE_MS = 2500;
const INTRO_MS = 1800;
/** Nebula tints for clusters, as "r, g, b". */
const NEBULAE = ["165, 184, 255", "180, 156, 255", "120, 200, 230", "205, 170, 255", "140, 160, 230", "91, 211, 154"];

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) / 4294967295;
}

function mix(a: string, b: string, t: number): string {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return `#${pa
    .map((v, i) => Math.round(v + (pb[i] - v) * t).toString(16).padStart(2, "0"))
    .join("")}`;
}

/** Hot files glow in the accent colour; other stars brighten from dim blue to white with heat. */
function starColor(n: GraphNode): string {
  if (n.hot) return GRAPH_COLORS.hot;
  if (n.is_test) return GRAPH_COLORS.test;
  return mix(GRAPH_COLORS.starDim, GRAPH_COLORS.starBright, Math.min(0.85, 0.4 + n.heat * 1.3));
}

/** A small seeded generator, so the same repository always draws the same galaxy. */
function rng(seed: number) {
  let a = Math.floor(seed * 2 ** 32) >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const GOLDEN = Math.PI * (3 - Math.sqrt(5));

/**
 * Lay the files out as a spiral galaxy.
 *
 * - The most depended-on files form the bright bulge, the most important nearest the centre.
 * - Louvain communities (files that link mostly to each other) each take a segment of one of two
 *   spiral arms, biggest nearest the core. Inside a segment a small ForceAtlas2 run keeps related
 *   files next to each other.
 * - Files with no links drift in a halo around the disc.
 */
function layoutGalaxy(g: Graph<NodeAttrs>) {
  const n = g.order;
  if (n === 0) return;
  const random = rng(hash(g.nodes().slice(0, 50).join("|")));
  const R = 60 * Math.sqrt(n);
  const community: Record<string, number> =
    g.size > 0 ? louvain(g, { getEdgeWeight: null, rng: random }) : {};
  const importance = (id: string) => {
    const a = g.getNodeAttributes(id);
    return a.importers + a.heat * 4;
  };
  const ranked = g.nodes().sort((x, y) => importance(y) - importance(x) || x.localeCompare(y));
  const bulgeCount = Math.min(28, Math.max(3, Math.round(n * 0.05)));
  const bulge = ranked.filter((id) => g.degree(id) > 0 && !g.getNodeAttribute(id, "is_test")).slice(0, bulgeCount);
  const inBulge = new Set(bulge);
  const rCore = R * 0.3;
  bulge.forEach((id, i) => {
    const r = rCore * Math.sqrt((i + 0.6) / bulge.length);
    g.mergeNodeAttributes(id, { x: Math.cos(i * GOLDEN) * r, y: Math.sin(i * GOLDEN) * r, community: -1 });
  });

  const groups = new Map<number, string[]>();
  const halo: string[] = [];
  for (const id of ranked) {
    if (inBulge.has(id)) continue;
    if (g.degree(id) === 0) {
      halo.push(id);
      continue;
    }
    const c = community[id] ?? -2;
    groups.set(c, [...(groups.get(c) ?? []), id]);
  }
  // Tiny communities join the halo rather than cut the arms into crumbs.
  for (const [c, ids] of [...groups]) {
    if (ids.length < 3 && groups.size > 4) {
      halo.push(...ids);
      groups.delete(c);
    }
  }
  const ordered = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0] - b[0]);
  const arms: { items: [number, string[]][]; total: number }[] = [
    { items: [], total: 0 },
    { items: [], total: 0 },
  ];
  for (const entry of ordered) {
    const arm = arms[0].total <= arms[1].total ? arms[0] : arms[1];
    arm.items.push(entry);
    arm.total += Math.pow(entry[1].length, 0.8) + 1.5;
  }

  const start = rCore * 1.25;
  const curve = (u: number, armIndex: number) => {
    const r = start + (R - start) * u;
    const theta = armIndex * Math.PI + 1.75 * Math.PI * Math.pow(u, 0.8);
    return { x: Math.cos(theta) * r, y: Math.sin(theta) * r };
  };

  arms.forEach((arm, armIndex) => {
    let cursor = 0;
    for (const [c, ids] of arm.items) {
      const span = (Math.pow(ids.length, 0.8) + 1.5) / Math.max(1, arm.total);
      const u0 = cursor + span * 0.08;
      const u1 = cursor + span * 0.92;
      cursor += span;
      // Local layout of the community.
      const sub = new Graph({ type: "undirected", multi: false, allowSelfLoops: false });
      for (const id of ids) sub.addNode(id, { x: random() * 10, y: random() * 10 });
      for (const id of ids) {
        g.forEachOutNeighbor(id, (nb) => {
          if (sub.hasNode(nb) && !sub.hasEdge(id, nb)) sub.addEdge(id, nb);
        });
      }
      if (ids.length > 2) {
        forceAtlas2.assign(sub, {
          iterations: ids.length < 100 ? 120 : 60,
          settings: { ...forceAtlas2.inferSettings(sub), gravity: 1.5, barnesHutOptimize: ids.length > 300 },
        });
      }
      let minX = Infinity;
      let maxX = -Infinity;
      let minY = Infinity;
      let maxY = -Infinity;
      sub.forEachNode((_, a) => {
        minX = Math.min(minX, a.x);
        maxX = Math.max(maxX, a.x);
        minY = Math.min(minY, a.y);
        maxY = Math.max(maxY, a.y);
      });
      // The longer side of the local layout runs along the arm.
      const swap = maxY - minY > maxX - minX;
      const width = R * (0.035 + 0.075 * Math.min(1, Math.sqrt(ids.length) / 14));
      sub.forEachNode((id, a) => {
        const along = swap ? (a.y - minY) / (maxY - minY || 1) : (a.x - minX) / (maxX - minX || 1);
        const across = (swap ? (a.x - minX) / (maxX - minX || 1) : (a.y - minY) / (maxY - minY || 1)) - 0.5;
        const u = u0 + along * (u1 - u0);
        const p = curve(u, armIndex);
        const q = curve(Math.min(1, u + 0.002), armIndex);
        const len = Math.hypot(q.x - p.x, q.y - p.y) || 1;
        const nx = -(q.y - p.y) / len;
        const ny = (q.x - p.x) / len;
        const off = across * width * (0.7 + 0.6 * u) + (random() - 0.5) * width * 0.15;
        g.mergeNodeAttributes(id, { x: p.x + nx * off, y: p.y + ny * off, community: c });
      });
    }
  });

  halo.forEach((id) => {
    const r = R * (1.03 + random() * 0.14);
    const th = random() * Math.PI * 2;
    g.mergeNodeAttributes(id, { x: Math.cos(th) * r, y: Math.sin(th) * r, community: -3 });
  });
  noverlap.assign(g, { maxIterations: 40, settings: { margin: 3, ratio: 1.1 } });
}

function buildGraph(view: GraphView): Graph<NodeAttrs> {
  const g = new Graph<NodeAttrs>({ type: "directed", multi: false, allowSelfLoops: false });
  const pinned = new Set(
    [...view.nodes]
      .filter((n) => n.importers > 0)
      .sort((a, b) => b.importers - a.importers)
      .slice(0, 3)
      .map((n) => n.id),
  );
  for (const n of view.nodes) {
    g.addNode(n.id, {
      ...n,
      x: 0,
      y: 0,
      size: (n.is_test ? 1.8 : 2.2) + 5 * Math.sqrt(n.heat),
      color: starColor(n),
      pinned: pinned.has(n.id),
      community: 0,
    });
  }
  for (const e of view.edges) {
    if (e.source === e.target || !g.hasNode(e.source) || !g.hasNode(e.target)) continue;
    if (g.hasEdge(e.source, e.target)) continue;
    g.addEdge(e.source, e.target, {
      size: Math.min(1.4, 0.35 + Math.log2(1 + e.weight) * 0.22),
      color: GRAPH_COLORS.thread,
      weight: e.weight,
      kinds: e.types.join(","),
    });
  }
  layoutGalaxy(g);
  // Threads fade as they multiply, so a big graph reads as stars rather than a mesh.
  const alpha = Math.min(0.12, 2.2 / Math.sqrt(Math.max(1, g.size)));
  g.updateEachEdgeAttributes((_, e) => ({ ...e, color: `rgba(140, 180, 230, ${alpha.toFixed(3)})` }));
  return g;
}

export interface GraphCanvasProps {
  view: GraphView;
  selected: string | null;
  onSelect: (id: string | null) => void;
  cycles: string[][];
  showCycles: boolean;
  query: string;
  /** Bumped by the parent to fly the camera to `selected`. */
  focusTick: number;
  /** A change analysis's blast cone: changed files and the depth of every affected file. */
  blast?: BlastOverlay | null;
}

export interface BlastOverlay {
  seeds: Set<string>;
  depth: Map<string, number>;
}

// Depth 1 is full strength; the cone fades as it spreads.
const BLAST_SHADES = [
  GRAPH_COLORS.blast,
  mix(GRAPH_COLORS.blast, GRAPH_COLORS.starDim, 0.35),
  mix(GRAPH_COLORS.blast, GRAPH_COLORS.starDim, 0.6),
];

type Star = { x: number; y: number; r: number; phase: number; speed: number; depth: number; tint: number };

function makeStarfield(w: number, h: number): Star[] {
  const count = Math.min(700, Math.round((w * h) / 2200));
  return Array.from({ length: count }, (_, i) => {
    const a = hash(`star${i}`);
    const b = hash(`star${i}b`);
    const c = hash(`star${i}c`);
    return {
      x: a,
      y: b,
      r: 0.25 + c * c * 1.1,
      phase: hash(`star${i}p`) * Math.PI * 2,
      speed: 0.0006 + hash(`star${i}s`) * 0.0018,
      depth: 0.15 + c * 0.6,
      tint: hash(`star${i}t`),
    };
  });
}

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export default function GraphCanvas({
  view,
  selected,
  onSelect,
  cycles,
  showCycles,
  query,
  focusTick,
  blast = null,
}: GraphCanvasProps) {
  const container = useRef<HTMLDivElement>(null);
  const backdrop = useRef<HTMLCanvasElement>(null);
  const effects = useRef<HTMLCanvasElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const [laidOut, setLaidOut] = useState(false);
  const [motion, setMotion] = useState(true);
  const motionRef = useRef(true);
  motionRef.current = motion;
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    const saved = window.localStorage.getItem(MOTION_KEY);
    setMotion(saved ? saved === "on" : !prefersReducedMotion());
  }, []);

  const cycleOf = useMemo(() => {
    const m = new Map<string, number>();
    cycles.forEach((c, i) => c.forEach((p) => m.set(p, i)));
    return m;
  }, [cycles]);

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return null;
    return new Set(
      view.nodes
        .filter((n) => (n.path ?? n.qualified_name ?? n.label).toLowerCase().includes(q))
        .map((n) => n.id),
    );
  }, [query, view.nodes]);

  // Everything the reducers and the animation loop read lives in a ref, so React re-renders
  // never rebuild sigma.
  const ui = useRef({
    selected,
    hovered: null as string | null,
    matches,
    showCycles,
    cycleOf,
    blast,
    lastInput: 0,
  });
  ui.current.blast = blast;
  ui.current.selected = selected;
  ui.current.matches = matches;
  ui.current.showCycles = showCycles;
  ui.current.cycleOf = cycleOf;

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    setLaidOut(false);
    let cancelled = false;
    let stopIntro: (() => void) | null = null;
    let raf = 0;
    // Let the "Laying out" state paint before the synchronous layout runs.
    const t = window.setTimeout(() => {
      if (cancelled) return;
      const g = buildGraph(view);
      const animate = motionRef.current && !prefersReducedMotion();
      // Fix the frame to the final layout, then start every star at the core and let it fly out.
      const targets: Record<string, { x: number; y: number }> = {};
      let minX = Infinity;
      let maxX = -Infinity;
      let minY = Infinity;
      let maxY = -Infinity;
      g.forEachNode((id, a) => {
        targets[id] = { x: a.x, y: a.y };
        minX = Math.min(minX, a.x);
        maxX = Math.max(maxX, a.x);
        minY = Math.min(minY, a.y);
        maxY = Math.max(maxY, a.y);
      });
      if (animate && g.order > 1) {
        g.updateEachNodeAttributes((id, a) => ({ ...a, x: targets[id].x * 0.04, y: targets[id].y * 0.04 }));
      }

      const sigma = new Sigma(g, el, {
        primitives: {
          nodes: {
            ...DEFAULT_NODE_PRIMITIVES,
            label: { font: { family: GeistMono.style.fontFamily, size: 11 }, color: GRAPH_COLORS.label, margin: 4 },
          },
          edges: {
            ...DEFAULT_EDGE_PRIMITIVES,
            extremities: [extremityArrow({ lengthRatio: 4, widthRatio: 3.2 })],
            defaultHead: "arrow",
          },
        },
        styles: {
          nodes: {
            ...DEFAULT_STYLES.nodes,
            labelColor: GRAPH_COLORS.label,
            backdropColor: "#0a0a0b",
            backdropShadowColor: "rgba(0, 0, 0, 0.6)",
            backdropBorderColor: "#2a2a30",
            backdropBorderWidth: 1,
          },
          edges: { ...DEFAULT_STYLES.edges },
        },
        settings: {
          // Star sizes are in screen pixels and grow gently as you zoom in.
          itemSizesReference: "screen",
          zoomToSizeRatioFunction: (ratio: number) => Math.pow(ratio, 0.6),
          labelRenderedSizeThreshold: 5,
          labelDensity: 0.3,
          labelGridCellSize: 150,
          hideEdgesOnMove: g.size > 3000,
          stagePadding: 48,
          zIndex: true,
          minCameraRatio: 0.05,
          // The container can be briefly zero-sized during navigation; sigma renders once it has a size.
          allowInvalidContainer: true,
          maxCameraRatio: 4,
        } as Record<string, unknown>,
        nodeReducer: (node, data, attrs) => {
          const s = ui.current;
          const focus = s.hovered ?? s.selected;
          const out = { ...data };
          const a = attrs as NodeAttrs;
          if (s.showCycles && s.cycleOf.has(node)) out.color = GRAPH_COLORS.cycle;
          if (a.pinned) out.labelVisibility = "visible";
          if (s.blast) {
            const d = s.blast.depth.get(node);
            if (s.blast.seeds.has(node)) {
              out.color = GRAPH_COLORS.seed;
              out.size = data.size * 1.4;
              out.labelVisibility = "visible";
              out.depth = "topNodes";
              out.zIndex = 3;
            } else if (d !== undefined) {
              out.color = BLAST_SHADES[Math.min(d, 3) - 1];
              out.labelVisibility = d === 1 ? "visible" : "auto";
              out.depth = "topNodes";
              out.zIndex = 2;
            } else if (!focus) {
              out.color = GRAPH_COLORS.dim;
              out.labelVisibility = "hidden";
              out.zIndex = 0;
            }
          }
          if (focus) {
            if (node === focus) {
              if (node === s.selected) out.color = GRAPH_COLORS.selected;
              out.size = data.size * 1.3;
              out.labelVisibility = "visible";
              out.depth = "topNodes";
              out.zIndex = 3;
            } else if (g.hasEdge(focus, node) || g.hasEdge(node, focus)) {
              out.labelVisibility = g.degree(focus) <= 40 || a.pinned ? "visible" : "auto";
              out.depth = "topNodes";
              out.zIndex = 2;
            } else {
              out.color = GRAPH_COLORS.dim;
              out.labelVisibility = "hidden";
              out.zIndex = 0;
            }
          } else if (s.matches) {
            if (s.matches.has(node)) {
              out.labelVisibility = "visible";
              out.depth = "topNodes";
              out.zIndex = 2;
            } else {
              out.color = GRAPH_COLORS.dim;
              out.labelVisibility = "hidden";
            }
          }
          return out;
        },
        edgeReducer: (edge, data) => {
          const s = ui.current;
          const focus = s.hovered ?? s.selected;
          const src = g.source(edge);
          const tgt = g.target(edge);
          const out = { ...data };
          if (focus) {
            if (src === focus) {
              out.color = GRAPH_COLORS.imports;
              out.size = Math.max(0.8, data.size * 1.4);
              out.depth = "topEdges";
            } else if (tgt === focus) {
              out.color = GRAPH_COLORS.importedBy;
              out.size = Math.max(0.8, data.size * 1.4);
              out.depth = "topEdges";
            } else {
              out.visibility = "hidden";
            }
            return out;
          }
          if (s.showCycles) {
            const cs = s.cycleOf.get(src);
            if (cs !== undefined && cs === s.cycleOf.get(tgt)) {
              out.color = GRAPH_COLORS.cycle;
              out.depth = "topEdges";
              out.size = Math.max(0.8, data.size * 1.4);
              return out;
            }
          }
          if (s.blast) {
            const inCone = (n: string) => s.blast!.seeds.has(n) || s.blast!.depth.has(n);
            // Edges point importer → imported; the blast travels the other way.
            if (inCone(src) && inCone(tgt) && !s.blast.seeds.has(src)) {
              out.color = GRAPH_COLORS.blastThread;
              out.size = Math.max(0.8, data.size * 1.2);
              out.depth = "topEdges";
            } else {
              out.visibility = "hidden";
            }
            return out;
          }
          if (s.matches && !(s.matches.has(src) && s.matches.has(tgt))) out.visibility = "hidden";
          return out;
        },
      });
      if (g.order > 1) sigma.setCustomBBox({ x: [minX, maxX], y: [minY, maxY] });
      const touch = () => {
        ui.current.lastInput = performance.now();
      };
      sigma.on("clickNode", ({ node }) => {
        touch();
        onSelectRef.current(node);
      });
      sigma.on("clickStage", () => {
        touch();
        onSelectRef.current(null);
      });
      sigma.on("enterNode", ({ node }) => {
        touch();
        ui.current.hovered = node;
        el.style.cursor = "pointer";
        sigma.refresh({ skipIndexation: true });
      });
      sigma.on("leaveNode", () => {
        touch();
        ui.current.hovered = null;
        el.style.cursor = "";
        sigma.refresh({ skipIndexation: true });
      });
      el.addEventListener("pointerdown", touch);
      el.addEventListener("wheel", touch, { passive: true });
      sigmaRef.current = sigma as unknown as Sigma;
      setLaidOut(true);

      const started = performance.now();
      if (animate && g.order > 1) {
        stopIntro = animateNodes(g, targets, { duration: INTRO_MS, easing: "cubicInOut" });
      }

      // ── The animation loop: backdrop, glow, comets and rotation ────────────────────
      const bg = backdrop.current!;
      const fx = effects.current!;
      const bctx = bg.getContext("2d")!;
      const fctx = fx.getContext("2d")!;
      let stars: Star[] = [];
      let twinklers: Star[] = [];
      // The starfield is painted once per size into two offscreen layers (far and near), which
      // each frame only shifts for parallax.
      const starLayers = [document.createElement("canvas"), document.createElement("canvas")];
      let w = 0;
      let h = 0;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const starRgb = (st: Star) => (st.tint > 0.85 ? "190, 200, 255" : st.tint > 0.7 ? "160, 240, 230" : "220, 230, 245");
      const paintStars = () => {
        starLayers.forEach((layer, li) => {
          layer.width = Math.round(w * dpr);
          layer.height = Math.round(h * dpr);
          const c = layer.getContext("2d")!;
          c.setTransform(dpr, 0, 0, dpr, 0, 0);
          for (const st of stars) {
            if ((st.depth > 0.45 ? 1 : 0) !== li) continue;
            c.fillStyle = `rgba(${starRgb(st)}, ${0.2 + st.depth * 0.55})`;
            c.beginPath();
            c.arc(st.x * w, st.y * h, st.r, 0, Math.PI * 2);
            c.fill();
          }
        });
      };
      // Soft round sprites, drawn once and stretched, instead of a gradient per glow per frame.
      const sprites = new Map<string, HTMLCanvasElement>();
      const sprite = (rgb: string, soft: boolean) => {
        const key = `${rgb}|${soft}`;
        let c = sprites.get(key);
        if (!c) {
          c = document.createElement("canvas");
          c.width = c.height = 128;
          const x = c.getContext("2d")!;
          const grad = x.createRadialGradient(64, 64, soft ? 0 : 9, 64, 64, 64);
          grad.addColorStop(0, `rgba(${rgb}, 1)`);
          grad.addColorStop(soft ? 0.5 : 0.4, `rgba(${rgb}, ${soft ? 0.35 : 0.3})`);
          grad.addColorStop(1, `rgba(${rgb}, 0)`);
          x.fillStyle = grad;
          x.fillRect(0, 0, 128, 128);
          sprites.set(key, c);
        }
        return c;
      };
      const resize = () => {
        const rect = el.getBoundingClientRect();
        if (rect.width === w && rect.height === h) return;
        w = rect.width;
        h = rect.height;
        for (const c of [bg, fx]) {
          c.width = Math.round(w * dpr);
          c.height = Math.round(h * dpr);
          c.style.width = `${w}px`;
          c.style.height = `${h}px`;
        }
        bctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        fctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        stars = makeStarfield(w, h);
        twinklers = stars.filter((_, i) => i % 9 === 0);
        paintStars();
      };

      // Cluster centres (from the final layout) light the nebulae.
      const nebulae = (() => {
        const acc = new Map<number, { x: number; y: number; n: number; r: number }>();
        g.forEachNode((id, a) => {
          const p = targets[id];
          if (a.community === -3) return; // the halo has no nebula
          const c = acc.get(a.community) ?? { x: 0, y: 0, n: 0, r: 0 };
          c.x += p.x;
          c.y += p.y;
          c.n += 1;
          acc.set(a.community, c);
        });
        const list = [...acc.entries()]
          .filter(([, c]) => c.n >= 3)
          .sort((a, b) => b[1].n - a[1].n)
          .slice(0, 12)
          .map(([cluster, c], i) => ({ cluster, x: c.x / c.n, y: c.y / c.n, n: c.n, r: 0, tint: NEBULAE[i % NEBULAE.length] }));
        for (const nb of list) {
          let r = 0;
          g.forEachNode((id, a) => {
            if (a.community === nb.cluster) r = Math.max(r, Math.hypot(targets[id].x - nb.x, targets[id].y - nb.y));
          });
          nb.r = Math.max(r * 0.9, 1);
        }
        return list;
      })();
      const glowing = g.filterNodes((_, a) => a.hot || a.heat > 0.35).slice(0, 80);
      const twinkleNodes = g.filterNodes((_, a) => !a.hot).slice(0, 400);

      const pxSize = (id: string) => {
        const d = sigma.getNodeDisplayData(id);
        return d ? sigma.scaleSize(d.size) : 0;
      };
      const toView = (id: string) => {
        const a = g.getNodeAttributes(id);
        return sigma.graphToViewport({ x: a.x, y: a.y });
      };

      const comet = (from: { x: number; y: number }, to: { x: number; y: number }, phase: number, rgb: string) => {
        for (let k = 0; k < 3; k++) {
          const tt = (phase + k / 3) % 1;
          const x = from.x + (to.x - from.x) * tt;
          const y = from.y + (to.y - from.y) * tt;
          const fade = Math.sin(Math.PI * tt);
          fctx.fillStyle = `rgba(${rgb}, ${0.18 * fade})`;
          fctx.beginPath();
          fctx.arc(x, y, 4.5, 0, Math.PI * 2);
          fctx.fill();
          fctx.fillStyle = `rgba(${rgb}, ${0.95 * fade})`;
          fctx.beginPath();
          fctx.arc(x, y, 1.7, 0, Math.PI * 2);
          fctx.fill();
        }
      };

      let lastDraw = 0;
      // Rotation redraws the whole graph. On a slow GPU, rotate in fewer, larger steps:
      // the interval adapts to how long frames actually take.
      // Very large graphs cost too much to redraw continuously; they hold still.
      const canRotate = g.size <= 4000;
      let lastTurn = 0;
      let turnEvery = 33;
      let frameEma = 16;
      let prevFrame = 0;
      const frame = (now: number) => {
        if (prevFrame) frameEma = frameEma * 0.9 + Math.min(500, now - prevFrame) * 0.1;
        prevFrame = now;
        raf = window.requestAnimationFrame(frame);
        // 30 frames a second is plenty for drifting stars and saves half the work.
        if (now - lastDraw < 30) return;
        const dt = Math.min(100, now - lastDraw);
        lastDraw = now;
        resize();
        if (!w || !h) return;
        const moving = motionRef.current && !prefersReducedMotion();
        const s = ui.current;
        const camera = sigma.getCamera();
        const intro = Math.min(1, (now - started) / INTRO_MS);

        // Slow rotation while nobody is steering.
        if (
          moving &&
          canRotate &&
          intro >= 1 &&
          !s.hovered &&
          now - s.lastInput > IDLE_MS &&
          !camera.isAnimating()
        ) {
          if (frameEma > 45) turnEvery = Math.min(400, turnEvery * 1.05);
          else if (frameEma < 24) turnEvery = Math.max(33, turnEvery * 0.97);
          if (now - lastTurn >= turnEvery) {
            camera.setState({ angle: camera.angle + ROTATION_SPEED * Math.min(500, now - (lastTurn || now - dt)) });
            lastTurn = now;
          }
        }

        // Backdrop: deep-space wash, nebulae, starfield.
        bctx.clearRect(0, 0, w, h);
        const cam = camera.getState();
        const nebulaAlpha = animate ? intro : 1;
        for (const nb of nebulae) {
          const c = sigma.graphToViewport({ x: nb.x, y: nb.y });
          const edgePt = sigma.graphToViewport({ x: nb.x + nb.r, y: nb.y });
          const r = Math.max(40, Math.hypot(edgePt.x - c.x, edgePt.y - c.y) * 1.6);
          bctx.globalAlpha = 0.085 * nebulaAlpha;
          bctx.drawImage(sprite(nb.tint, true), c.x - r, c.y - r, r * 2, r * 2);
        }
        bctx.globalAlpha = 1;
        // Distant stars drift a little against the camera (parallax): the far layer less.
        starLayers.forEach((layer, li) => {
          const k = li ? 0.25 : 0.1;
          const ox = (((-cam.x * w * k) % w) + w) % w;
          const oy = (((cam.y * h * k) % h) + h) % h;
          for (const dx of [ox - w, ox]) for (const dy of [oy - h, oy]) bctx.drawImage(layer, dx, dy, w, h);
        });
        if (moving) {
          for (const st of twinklers) {
            const tw = Math.max(0, Math.sin(st.phase + now * st.speed));
            if (tw < 0.4) continue;
            const k = st.depth > 0.45 ? 0.25 : 0.1;
            const px = (((st.x * w - cam.x * w * k) % w) + w) % w;
            const py = (((st.y * h + cam.y * h * k) % h) + h) % h;
            bctx.fillStyle = `rgba(${starRgb(st)}, ${0.6 * tw})`;
            bctx.beginPath();
            bctx.arc(px, py, st.r + 0.6, 0, Math.PI * 2);
            bctx.fill();
          }
        }

        // Glow under hot files (and blast seeds), breathing slowly.
        const halo = (id: string, rgb: string, strength: number) => {
          const p = toView(id);
          if (p.x < -60 || p.y < -60 || p.x > w + 60 || p.y > h + 60) return;
          const base = Math.max(3, pxSize(id));
          const breathe = moving ? 0.85 + 0.15 * Math.sin(now * 0.0021 + hash(id) * 6.28) : 1;
          const r = base * 4.2 * breathe;
          bctx.globalAlpha = 0.42 * strength;
          bctx.drawImage(sprite(rgb, false), p.x - r, p.y - r, r * 2, r * 2);
          bctx.globalAlpha = 1;
        };
        const focus = s.hovered ?? s.selected;
        if (s.blast) {
          for (const id of s.blast.seeds) if (g.hasNode(id)) halo(id, "255, 90, 78", 1);
        } else {
          for (const id of glowing) {
            const a = g.getNodeAttributes(id);
            const dimmed = (focus && id !== focus && !g.areNeighbors(focus, id)) || (s.matches && !s.matches.has(id));
            if (!dimmed) halo(id, a.hot ? "165, 184, 255" : "225, 230, 255", a.hot ? 1 : 0.45);
          }
        }

        // Effects above the stars: twinkles, comets and the selection ring.
        fctx.clearRect(0, 0, w, h);
        if (moving && !focus && !s.blast && !s.matches) {
          // A few stars catch the light at a time.
          const slot = Math.floor(now / 900);
          for (let i = 0; i < 5 && twinkleNodes.length; i++) {
            const id = twinkleNodes[Math.floor(hash(`${slot}:${i}`) * twinkleNodes.length)];
            const life = (now % 900) / 900;
            const p = toView(id);
            const a = Math.sin(Math.PI * life) * 0.9;
            const len = 2 + Math.max(2, pxSize(id)) * 1.1;
            fctx.strokeStyle = `rgba(235, 245, 255, ${a * 0.55})`;
            fctx.lineWidth = 1;
            fctx.beginPath();
            fctx.moveTo(p.x - len, p.y);
            fctx.lineTo(p.x + len, p.y);
            fctx.moveTo(p.x, p.y - len);
            fctx.lineTo(p.x, p.y + len);
            fctx.stroke();
          }
        }
        const clock = moving ? now / 1500 : 0.5;
        if (focus && g.hasNode(focus)) {
          let drawn = 0;
          g.forEachEdge(focus, (edge, _attrs, src, tgt) => {
            if (drawn++ > 150) return;
            const phase = (clock + hash(edge)) % 1;
            // Imports flow out of the file (indigo); importers flow into it (teal).
            if (src === focus) comet(toView(src), toView(tgt), phase, "180, 156, 255");
            else comet(toView(src), toView(tgt), phase, "91, 211, 154");
          });
        } else if (s.blast) {
          let drawn = 0;
          const inCone = (n: string) => s.blast!.seeds.has(n) || s.blast!.depth.has(n);
          g.forEachEdge((edge, _attrs, src, tgt) => {
            if (drawn > 400 || !inCone(src) || !inCone(tgt) || s.blast!.seeds.has(src)) return;
            drawn++;
            // The shock travels from the changed file out to the files that depend on it.
            comet(toView(tgt), toView(src), (clock * 0.8 + hash(edge)) % 1, "255, 148, 64");
          });
        } else if (s.showCycles && s.cycleOf.size) {
          g.forEachEdge((edge, _attrs, src, tgt) => {
            const cs = s.cycleOf.get(src);
            if (cs === undefined || cs !== s.cycleOf.get(tgt)) return;
            comet(toView(src), toView(tgt), (clock + hash(edge)) % 1, "242, 193, 78");
          });
        }
        if (s.selected && g.hasNode(s.selected)) {
          const p = toView(s.selected);
          const base = Math.max(4, pxSize(s.selected));
          const pulse = moving ? (now % 1800) / 1800 : 0.3;
          fctx.strokeStyle = `rgba(230, 237, 243, ${0.7 * (1 - pulse)})`;
          fctx.lineWidth = 1.5;
          fctx.beginPath();
          fctx.arc(p.x, p.y, base + 4 + pulse * 16, 0, Math.PI * 2);
          fctx.stroke();
          fctx.strokeStyle = "rgba(230, 237, 243, 0.55)";
          fctx.beginPath();
          fctx.arc(p.x, p.y, base + 3, 0, Math.PI * 2);
          fctx.stroke();
        }
      };
      raf = window.requestAnimationFrame(frame);
      (el as HTMLDivElement & { __cleanup?: () => void }).__cleanup = () => {
        el.removeEventListener("pointerdown", touch);
        el.removeEventListener("wheel", touch);
      };
    }, 30);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
      window.cancelAnimationFrame(raf);
      stopIntro?.();
      (el as HTMLDivElement & { __cleanup?: () => void }).__cleanup?.();
      sigmaRef.current?.kill();
      sigmaRef.current = null;
    };
  }, [view]);

  // Re-run reducers whenever the selection or highlight inputs change.
  useEffect(() => {
    sigmaRef.current?.refresh({ skipIndexation: true });
  }, [selected, matches, showCycles, cycleOf, blast, laidOut]);

  useEffect(() => {
    const sigma = sigmaRef.current;
    if (!sigma || !selected || !focusTick) return;
    const d = sigma.getNodeDisplayData(selected);
    if (!d) return;
    ui.current.lastInput = performance.now();
    const camera = sigma.getCamera();
    // Small graphs already fit comfortably; only zoom in when there is a crowd to cut through.
    const ratio = sigma.getGraph().order < 150 ? camera.ratio : Math.min(camera.ratio, 0.6);
    camera.animate({ x: d.x, y: d.y, ratio }, { duration: 450 });
  }, [focusTick, selected, laidOut]);

  const cam = () => sigmaRef.current?.getCamera();
  const toggleMotion = () => {
    const next = !motion;
    setMotion(next);
    window.localStorage.setItem(MOTION_KEY, next ? "on" : "off");
  };

  return (
    <div className="relative h-full w-full overflow-hidden bg-[radial-gradient(ellipse_at_center,#080a12_0%,#000000_72%)]">
      <canvas ref={backdrop} aria-hidden className="pointer-events-none absolute inset-0" />
      <div ref={container} data-testid="graph-canvas" data-lenis-prevent className="absolute inset-0" />
      <canvas ref={effects} aria-hidden className="pointer-events-none absolute inset-0" />
      {!laidOut && (
        <div className="absolute inset-0 grid place-items-center text-[13px] text-muted">
          Laying out {view.nodes.length.toLocaleString()} files…
        </div>
      )}
      <div className="absolute right-3 bottom-3 flex flex-col overflow-hidden rounded-xl border border-line-strong bg-black/70 backdrop-blur-md">
        {[
          { label: "Zoom in", icon: Plus, run: () => cam()?.zoomIn({ duration: 200 }) },
          { label: "Zoom out", icon: Minus, run: () => cam()?.zoomOut({ duration: 200 }) },
          { label: "Fit graph", icon: Maximize2, run: () => cam()?.reset({ duration: 300 }) },
          {
            label: motion ? "Pause motion" : "Play motion",
            icon: motion ? Pause : Play,
            run: toggleMotion,
          },
        ].map(({ label, icon: Icon, run }) => (
          <button
            key={label}
            onClick={run}
            aria-label={label}
            title={label}
            className="grid h-8 w-8 place-items-center text-muted hover:bg-panel-2 hover:text-ink"
          >
            <Icon size={15} />
          </button>
        ))}
      </div>
    </div>
  );
}

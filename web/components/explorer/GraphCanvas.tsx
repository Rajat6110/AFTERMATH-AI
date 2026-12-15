"use client";

import Graph from "graphology";
import forceAtlas2 from "graphology-layout-forceatlas2";
import noverlap from "graphology-layout-noverlap";
import { Maximize2, Minus, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import Sigma, { DEFAULT_STYLES } from "sigma";
import { DEFAULT_EDGE_PRIMITIVES, DEFAULT_NODE_PRIMITIVES } from "sigma/primitives";
import { extremityArrow } from "sigma/rendering";
import type { GraphNode, GraphView } from "@/lib/types";
import { GRAPH_COLORS } from "./colors";


type NodeAttrs = GraphNode & { x: number; y: number; size: number; color: string; pinned: boolean };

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

function baseColor(n: GraphNode): string {
  if (n.hot) return GRAPH_COLORS.hot;
  if (n.is_test) return GRAPH_COLORS.test;
  return mix(GRAPH_COLORS.cold, GRAPH_COLORS.hot, Math.min(0.55, n.heat * 0.9));
}

/** Build a graphology graph with a deterministic, cluster-seeded ForceAtlas2 layout. */
function buildGraph(view: GraphView): Graph<NodeAttrs> {
  const g = new Graph<NodeAttrs>({ type: "directed", multi: false, allowSelfLoops: false });
  const clusters = [...new Set(view.nodes.map((n) => n.cluster))].sort((a, b) => a - b);
  const R = Math.sqrt(view.nodes.length) * 12;
  // Always label the most-imported files; everything else follows Sigma's label density.
  const pinned = new Set(
    [...view.nodes]
      .filter((n) => n.importers > 0)
      .sort((a, b) => b.importers - a.importers)
      .slice(0, 15)
      .map((n) => n.id),
  );
  for (const n of view.nodes) {
    const ci = clusters.indexOf(n.cluster);
    const angle = (2 * Math.PI * ci) / Math.max(1, clusters.length);
    const r = clusters.length > 1 ? R : 0;
    g.addNode(n.id, {
      ...n,
      x: Math.cos(angle) * r + (hash(n.id) - 0.5) * R * 0.6,
      y: Math.sin(angle) * r + (hash(`${n.id}#y`) - 0.5) * R * 0.6,
      size: (n.is_test ? 1.8 : 2.6) + 8 * Math.sqrt(n.heat),
      color: baseColor(n),
      pinned: pinned.has(n.id),
    });
  }
  for (const e of view.edges) {
    if (e.source === e.target || !g.hasNode(e.source) || !g.hasNode(e.target)) continue;
    if (g.hasEdge(e.source, e.target)) continue;
    g.addEdge(e.source, e.target, {
      size: Math.min(2.4, 0.5 + Math.log2(1 + e.weight) * 0.35),
      color: GRAPH_COLORS.edge,
      weight: e.weight,
      kinds: e.types.join(","),
    });
  }
  const n = g.order;
  if (n > 1) {
    const settings = forceAtlas2.inferSettings(g);
    forceAtlas2.assign(g, {
      iterations: n < 200 ? 300 : n < 800 ? 160 : 90,
      settings: { ...settings, barnesHutOptimize: n > 400, gravity: 1.2, scalingRatio: 6 },
      getEdgeWeight: null,
    });
    noverlap.assign(g, { maxIterations: 60, settings: { margin: 2, ratio: 1.1 } });
  }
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
const BLAST_SHADES = [GRAPH_COLORS.blast, mix(GRAPH_COLORS.blast, GRAPH_COLORS.cold, 0.35), mix(GRAPH_COLORS.blast, GRAPH_COLORS.cold, 0.6)];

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
  const sigmaRef = useRef<Sigma | null>(null);
  const [laidOut, setLaidOut] = useState(false);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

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

  // Everything the reducers read lives in a ref so React re-renders never rebuild sigma.
  const ui = useRef({
    selected,
    hovered: null as string | null,
    matches,
    showCycles,
    cycleOf,
    blast,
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
    // Let the "Laying out" state paint before the synchronous layout runs.
    const t = window.setTimeout(() => {
      if (cancelled) return;
      const g = buildGraph(view);
      const sigma = new Sigma(g, el, {
        primitives: {
          nodes: {
            ...DEFAULT_NODE_PRIMITIVES,
            label: { font: { family: "IBM Plex Mono", size: 11 }, color: GRAPH_COLORS.label, margin: 4 },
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
            backdropColor: "#101823",
            backdropShadowColor: "rgba(0, 0, 0, 0.6)",
            backdropBorderColor: "#27384a",
            backdropBorderWidth: 1,
          },
          edges: { ...DEFAULT_STYLES.edges },
        },
        settings: {
          labelRenderedSizeThreshold: 9,
          labelDensity: 0.5,
          labelGridCellSize: 110,
          hideEdgesOnMove: g.size > 3000,
          stagePadding: 40,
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
              out.size = data.size * 1.35;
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
              out.size = data.size * 1.2;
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
              out.size = Math.max(1, data.size * 1.3);
              out.depth = "topEdges";
            } else if (tgt === focus) {
              out.color = GRAPH_COLORS.importedBy;
              out.size = Math.max(1, data.size * 1.3);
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
              out.size = Math.max(1, data.size * 1.3);
              return out;
            }
          }
          if (s.blast) {
            const inCone = (n: string) => s.blast!.seeds.has(n) || s.blast!.depth.has(n);
            // Edges point importer → imported; the blast travels the other way.
            if (inCone(src) && inCone(tgt) && !s.blast.seeds.has(src)) {
              out.color = GRAPH_COLORS.blast;
              out.size = Math.max(1, data.size * 1.2);
              out.depth = "topEdges";
            } else {
              out.color = GRAPH_COLORS.edgeDim;
            }
            return out;
          }
          if (s.matches && !(s.matches.has(src) && s.matches.has(tgt))) out.color = GRAPH_COLORS.edgeDim;
          return out;
        },
      });
      sigma.on("clickNode", ({ node }) => onSelectRef.current(node));
      sigma.on("clickStage", () => onSelectRef.current(null));
      sigma.on("enterNode", ({ node }) => {
        ui.current.hovered = node;
        el.style.cursor = "pointer";
        sigma.refresh({ skipIndexation: true });
      });
      sigma.on("leaveNode", () => {
        ui.current.hovered = null;
        el.style.cursor = "";
        sigma.refresh({ skipIndexation: true });
      });
      sigmaRef.current = sigma as unknown as Sigma;
      setLaidOut(true);
    }, 30);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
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
    const camera = sigma.getCamera();
    // Small graphs already fit comfortably; only zoom in when there is a crowd to cut through.
    const ratio = sigma.getGraph().order < 150 ? camera.ratio : Math.min(camera.ratio, 0.6);
    camera.animate({ x: d.x, y: d.y, ratio }, { duration: 450 });
  }, [focusTick, selected, laidOut]);

  const cam = () => sigmaRef.current?.getCamera();

  return (
    <div className="relative h-full w-full">
      <div ref={container} data-testid="graph-canvas" className="absolute inset-0" />
      {!laidOut && (
        <div className="absolute inset-0 grid place-items-center text-[13px] text-muted">
          Laying out {view.nodes.length.toLocaleString()} files…
        </div>
      )}
      <div className="absolute right-3 bottom-3 flex flex-col overflow-hidden rounded-lg border border-line bg-panel/90">
        {[
          { label: "Zoom in", icon: Plus, run: () => cam()?.zoomIn({ duration: 200 }) },
          { label: "Zoom out", icon: Minus, run: () => cam()?.zoomOut({ duration: 200 }) },
          { label: "Fit graph", icon: Maximize2, run: () => cam()?.reset({ duration: 300 }) },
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

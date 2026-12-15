// Palette, kept in step with the @theme tokens in globals.css.
export const GRAPH_COLORS = {
  bg: "#070b10",
  cold: "#3a4a5c",
  hot: "#2dd4bf",
  selected: "#e6edf3",
  importedBy: "#2dd4bf",
  imports: "#818cf8",
  cycle: "#facc15",
  test: "#7d82c0",
  dim: "#2a3a52",
  edge: "#223142",
  starDim: "#3f5372",
  starBright: "#e3eeff",
  // Faint threads between stars; links light up when a file is hovered or selected.
  thread: "rgba(140, 180, 230, 0.09)",
  blastThread: "rgba(251, 146, 60, 0.45)",
  edgeDim: "#111821",
  label: "#c3ceda",
  seed: "#f87171",
  blast: "#fb923c",
} as const;

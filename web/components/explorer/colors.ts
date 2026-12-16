// Palette for the graph, kept in step with the @theme tokens in globals.css.
export const GRAPH_COLORS = {
  bg: "#000000",
  cold: "#3d4458",
  hot: "#a5b8ff", // Rigel: the most depended-on files
  selected: "#ffffff",
  importedBy: "#5bd39a",
  imports: "#b49cff",
  cycle: "#f2c14e",
  test: "#8a84c4",
  dim: "#262a36",
  edge: "#1c1f29",
  edgeDim: "#0d0f14",
  starDim: "#3d4458",
  starBright: "#eef1ff",
  // Faint threads between stars; links light up when a file is hovered or selected.
  thread: "rgba(170, 185, 230, 0.09)",
  blastThread: "rgba(255, 148, 64, 0.45)",
  label: "#d4d6de",
  seed: "#ff5a4e",
  blast: "#ff9440",
} as const;

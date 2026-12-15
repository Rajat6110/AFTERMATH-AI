// Muted, distinguishable hues that sit on the navy canvas without fighting the teal accent.
const COLORS: Record<string, string> = {
  Python: "#5b9bd5",
  TypeScript: "#3fb6c9",
  JavaScript: "#e2c35c",
  Go: "#58c4dc",
  Rust: "#d08a5b",
  Java: "#c97a4a",
  Kotlin: "#a47be0",
  Ruby: "#d0605e",
  PHP: "#8a8fd4",
  "C#": "#6fb36f",
  C: "#8b9aa8",
  "C++": "#d46a9a",
  Shell: "#8fcf7a",
  HTML: "#e07b53",
  CSS: "#7d6fd6",
  SCSS: "#c46fa6",
  SQL: "#c9a66b",
  Dockerfile: "#4c9ad8",
  Makefile: "#9aa86b",
  Vue: "#55b58a",
  Svelte: "#e46f45",
};

export function languageColor(name: string | null | undefined): string {
  if (!name) return "#3a4756";
  if (COLORS[name]) return COLORS[name];
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return `hsl(${h} 35% 58%)`;
}

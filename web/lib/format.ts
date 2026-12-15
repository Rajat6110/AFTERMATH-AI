export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 45) return "just now";
  const units: [number, string][] = [
    [60, "m"],
    [3600, "h"],
    [86400, "d"],
    [2592000, "mo"],
    [31536000, "y"],
  ];
  let label = `${Math.round(s / 60)}m`;
  for (let i = 0; i < units.length; i++) {
    const next = units[i + 1];
    if (!next || s < next[0]) {
      label = `${Math.max(1, Math.round(s / units[i][0]))}${units[i][1]}`;
      break;
    }
  }
  return `${label} ago`;
}

export function compact(n: number | undefined | null): string {
  if (n == null) return "—";
  if (n < 1000) return String(n);
  if (n < 1_000_000) return `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`;
  return `${(n / 1_000_000).toFixed(1)}M`;
}

export function bytes(n: number | undefined | null): string {
  if (n == null) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

export const EXCLUSION_LABELS: Record<string, string> = {
  secret: "Possible secret",
  vendored: "Vendored dependency",
  generated: "Generated file",
  too_large: "Over size limit",
  binary: "Binary file",
  symlink: "Symlink",
  submodule: "Git submodule",
};

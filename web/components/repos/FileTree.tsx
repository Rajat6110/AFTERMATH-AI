"use client";

import clsx from "clsx";
import { ChevronRight, EyeOff, FileCode2, Folder, FolderOpen } from "lucide-react";
import { useMemo, useState } from "react";
import { EXCLUSION_LABELS } from "@/lib/format";
import { languageColor } from "@/lib/languages";
import type { FileEntry } from "@/lib/types";

interface Node {
  name: string;
  path: string;
  file?: FileEntry;
  children: Map<string, Node>;
  count: number;
}

function build(files: FileEntry[]): Node {
  const root: Node = { name: "", path: "", children: new Map(), count: 0 };
  for (const f of files) {
    const parts = f.path.split("/");
    let node = root;
    node.count++;
    parts.forEach((part, i) => {
      const path = parts.slice(0, i + 1).join("/");
      let child = node.children.get(part);
      if (!child) {
        child = { name: part, path, children: new Map(), count: 0 };
        node.children.set(part, child);
      }
      child.count++;
      if (i === parts.length - 1) child.file = f;
      node = child;
    });
  }
  return root;
}

function sorted(node: Node): Node[] {
  return [...node.children.values()].sort((a, b) => {
    const ad = a.file ? 1 : 0;
    const bd = b.file ? 1 : 0;
    return ad - bd || a.name.localeCompare(b.name);
  });
}

function TreeNode({
  node,
  depth,
  selected,
  onSelect,
  forceOpen,
}: {
  node: Node;
  depth: number;
  selected: string | null;
  onSelect: (f: FileEntry) => void;
  forceOpen: boolean;
}) {
  const [open, setOpen] = useState(depth < 1);
  const isOpen = open || forceOpen;
  const pad = { paddingLeft: `${8 + depth * 14}px` };

  if (node.file) {
    const f = node.file;
    const excluded = !!f.excluded_reason;
    return (
      <button
        onClick={() => onSelect(f)}
        style={pad}
        title={excluded ? `${EXCLUSION_LABELS[f.excluded_reason!] ?? f.excluded_reason} — not read` : f.path}
        className={clsx(
          "flex w-full items-center gap-2 rounded-md py-1 pr-2 text-left font-mono text-[12.5px]",
          selected === f.path ? "bg-accent/10 text-accent" : "hover:bg-panel-2",
          excluded ? "text-faint" : "text-ink",
        )}
      >
        {excluded ? (
          <EyeOff size={13} className="shrink-0" />
        ) : (
          <FileCode2 size={13} className="shrink-0" style={{ color: languageColor(f.language) }} />
        )}
        <span className={clsx("truncate", excluded && "line-through decoration-faint/60")}>{node.name}</span>
        {!excluded && f.loc > 0 && <span className="ml-auto pl-2 text-[10.5px] text-faint">{f.loc}</span>}
      </button>
    );
  }

  return (
    <div>
      <button
        onClick={() => setOpen(!isOpen)}
        style={pad}
        aria-expanded={isOpen}
        className="flex w-full items-center gap-1.5 rounded-md py-1 pr-2 text-left font-mono text-[12.5px] text-muted hover:bg-panel-2 hover:text-ink"
      >
        <ChevronRight size={12} className={clsx("shrink-0 transition-transform", isOpen && "rotate-90")} />
        {isOpen ? <FolderOpen size={13} className="shrink-0 text-accent/80" /> : <Folder size={13} className="shrink-0" />}
        <span className="truncate">{node.name}</span>
        <span className="ml-auto pl-2 text-[10.5px] text-faint">{node.count}</span>
      </button>
      {isOpen && (
        <div>
          {sorted(node).map((c) => (
            <TreeNode key={c.path} node={c} depth={depth + 1} selected={selected} onSelect={onSelect} forceOpen={forceOpen} />
          ))}
        </div>
      )}
    </div>
  );
}

export function FileTree({
  files,
  selected,
  onSelect,
}: {
  files: FileEntry[];
  selected: string | null;
  onSelect: (f: FileEntry) => void;
}) {
  const [q, setQ] = useState("");
  const [showExcluded, setShowExcluded] = useState(true);
  const visible = useMemo(
    () =>
      files.filter(
        (f) =>
          (showExcluded || !f.excluded_reason) &&
          (!q || f.path.toLowerCase().includes(q.toLowerCase())),
      ),
    [files, q, showExcluded],
  );
  const root = useMemo(() => build(visible), [visible]);
  const excludedCount = files.filter((f) => f.excluded_reason).length;

  return (
    <div>
      <input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Find a file"
        aria-label="Find a file"
        className="mb-2 h-8 w-full rounded-md border border-line bg-bg px-2.5 font-mono text-xs text-ink placeholder:text-faint focus:border-accent focus:outline-none"
      />
      <label className="mb-2 flex items-center gap-2 text-xs text-muted">
        <input
          type="checkbox"
          checked={showExcluded}
          onChange={(e) => setShowExcluded(e.target.checked)}
          className="accent-[var(--color-accent)]"
        />
        Show excluded files ({excludedCount})
      </label>
      <div className="max-h-[62vh] overflow-y-auto pr-1">
        {sorted(root).map((n) => (
          <TreeNode key={n.path} node={n} depth={0} selected={selected} onSelect={onSelect} forceOpen={q.length > 0} />
        ))}
        {visible.length === 0 && <p className="px-2 py-3 text-xs text-muted">No files match.</p>}
      </div>
    </div>
  );
}

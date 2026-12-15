"use client";

import { useQuery } from "@tanstack/react-query";
import { EyeOff, X } from "lucide-react";
import { EmptyState } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import { bytes, EXCLUSION_LABELS } from "@/lib/format";
import { languageColor } from "@/lib/languages";
import type { FileContent, FileEntry } from "@/lib/types";

export function FilePreview({
  repoId,
  file,
  onClose,
  highlightLine,
}: {
  repoId: number;
  file: FileEntry;
  onClose: () => void;
  highlightLine?: number | null;
}) {
  const excluded = !!file.excluded_reason;
  const { data, error, isLoading } = useQuery({
    queryKey: ["file", repoId, file.path],
    queryFn: () => api.get<FileContent>(`/api/repos/${repoId}/file?path=${encodeURIComponent(file.path)}`),
    enabled: !excluded,
  });

  return (
    <section className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-line bg-panel">
      <header className="flex items-center gap-3 border-b border-line px-4 py-3">
        <span className="h-2 w-2 rounded-full" style={{ background: languageColor(file.language) }} />
        <p className="truncate font-mono text-[13px] text-ink">{file.path}</p>
        <span className="ml-auto shrink-0 text-xs text-muted">
          {file.language ?? "Unknown"} · {file.loc} lines · {bytes(file.size)}
        </span>
        <button onClick={onClose} className="text-muted hover:text-ink" aria-label="Close file">
          <X size={16} />
        </button>
      </header>
      {excluded ? (
        <div className="p-5">
          <EmptyState title="Not read by Aftermath">
            <span className="flex items-center gap-2">
              <EyeOff size={14} />
              {EXCLUSION_LABELS[file.excluded_reason!] ?? file.excluded_reason}. This file is listed so
              nothing is hidden from you, but its contents are never read, indexed or served.
            </span>
          </EmptyState>
        </div>
      ) : isLoading ? (
        <p className="p-5 text-sm text-muted">Loading…</p>
      ) : error ? (
        <p className="p-5 text-sm text-seed">{error instanceof ApiError ? error.message : "Could not load file."}</p>
      ) : data ? (
        <div className="max-h-[70vh] overflow-auto bg-panel-2/40 py-2 font-mono text-[12.5px] leading-[1.6]">
          <table className="w-full border-collapse">
            <tbody>
              {data.content.split("\n").map((line, i) => (
                <tr
                  key={i}
                  id={`L${i + 1}`}
                  className={highlightLine === i + 1 ? "bg-accent/10" : "hover:bg-panel-2"}
                >
                  <td className="w-12 pr-4 pl-4 text-right align-top text-faint select-none">{i + 1}</td>
                  <td className="pr-4 whitespace-pre text-ink/90">{line || " "}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.truncated && <p className="px-4 py-2 text-xs text-warn">File truncated at 512 KB.</p>}
        </div>
      ) : null}
    </section>
  );
}

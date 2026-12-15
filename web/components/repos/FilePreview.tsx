"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { EyeOff, X } from "lucide-react";
import { useEffect, useRef } from "react";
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
  fill,
}: {
  repoId: number;
  file: FileEntry;
  onClose: () => void;
  highlightLine?: number | null;
  /** Grow to the parent's height instead of capping at 70vh. */
  fill?: boolean;
}) {
  const excluded = !!file.excluded_reason;
  const { data, error, isLoading } = useQuery({
    queryKey: ["file", repoId, file.path],
    queryFn: () => api.get<FileContent>(`/api/repos/${repoId}/file?path=${encodeURIComponent(file.path)}`),
    enabled: !excluded,
  });
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!data || !highlightLine) return;
    body.current?.querySelector(`[data-line="${highlightLine}"]`)?.scrollIntoView({ block: "center" });
  }, [data, highlightLine]);

  return (
    <section
      className={clsx(
        "flex min-h-0 flex-col overflow-hidden rounded-xl border border-line bg-panel",
        fill && "h-full",
      )}
    >
      <header className="flex items-center gap-3 border-b border-line px-4 py-3">
        <span className="h-2 w-2 rounded-full" style={{ background: languageColor(file.language) }} />
        <p className="truncate font-mono text-[13px] text-ink">{file.path}</p>
        <span className="ml-auto shrink-0 text-xs text-muted">
          {data?.language ?? file.language ?? "Unknown"} · {data?.loc ?? file.loc} lines ·{" "}
          {bytes(data?.size ?? file.size)}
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
        <div
          ref={body}
          className={clsx(
            "overflow-auto bg-panel-2/40 py-2 font-mono text-[12.5px] leading-[1.6]",
            fill ? "min-h-0 flex-1" : "max-h-[70vh]",
          )}
        >
          <table className="w-full border-collapse">
            <tbody>
              {data.content.split("\n").map((line, i) => (
                <tr
                  key={i}
                  data-line={i + 1}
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

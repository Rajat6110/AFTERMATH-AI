import type { LanguageStat } from "@/lib/types";
import { languageColor } from "@/lib/languages";

export function LanguageBar({
  languages,
  showLegend = true,
  max = 5,
}: {
  languages: LanguageStat[] | undefined;
  showLegend?: boolean;
  max?: number;
}) {
  const code = (languages ?? []).filter((l) => l.is_code && l.share > 0);
  if (!code.length) return <div className="h-1.5 rounded-full bg-line" />;
  const head = code.slice(0, max);
  const rest = code.slice(max).reduce((a, l) => a + l.share, 0);
  return (
    <div>
      <div className="flex h-1.5 gap-px overflow-hidden rounded-full">
        {head.map((l) => (
          <div
            key={l.name}
            title={`${l.name} ${(l.share * 100).toFixed(1)}%`}
            style={{ width: `${l.share * 100}%`, background: languageColor(l.name) }}
          />
        ))}
        {rest > 0 && <div style={{ width: `${rest * 100}%` }} className="bg-faint" />}
      </div>
      {showLegend && (
        <ul className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
          {head.map((l) => (
            <li key={l.name} className="flex items-center gap-1.5 text-xs text-muted">
              <span className="h-2 w-2 rounded-full" style={{ background: languageColor(l.name) }} />
              {l.name}
              <span className="font-mono text-faint">{(l.share * 100).toFixed(0)}%</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

import { initials } from "@/lib/format";

const HUES = [172, 200, 28, 262, 340, 96, 48];

export function Avatars({ people, total }: { people: { name: string }[]; total?: number }) {
  const shown = people.slice(0, 4);
  const extra = (total ?? people.length) - shown.length;
  return (
    <div className="flex items-center">
      {shown.map((p, i) => {
        let h = 0;
        for (const ch of p.name) h = (h + ch.charCodeAt(0)) % HUES.length;
        return (
          <span
            key={p.name}
            title={p.name}
            className="-ml-1.5 flex h-7 w-7 items-center justify-center rounded-full border-2 border-panel text-[9.5px] font-semibold tracking-tight text-bg first:ml-0"
            style={{ background: `hsl(${HUES[h]} 55% 62%)`, zIndex: 10 - i }}
          >
            {initials(p.name)}
          </span>
        );
      })}
      {extra > 0 && <span className="ml-1.5 text-xs text-muted">+{extra}</span>}
    </div>
  );
}

import type { ReactNode } from "react";
import { EmptyState, PageHeader } from "./primitives";

export function PhasePlaceholder({
  section,
  title,
  icon,
  phase,
  description,
  bullets,
}: {
  section: string;
  title: string;
  icon: ReactNode;
  phase: number;
  description: string;
  bullets: string[];
}) {
  return (
    <>
      <PageHeader section={section} icon={icon} title={title} description={description} />
      <EmptyState title={`Arrives in phase ${phase}`} className="max-w-2xl">
        <ul className="list-disc space-y-1 pl-5">
          {bullets.map((b) => (
            <li key={b}>{b}</li>
          ))}
        </ul>
      </EmptyState>
    </>
  );
}

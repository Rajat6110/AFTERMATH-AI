import { Waypoints } from "lucide-react";
import { PhasePlaceholder } from "@/components/ui/PhasePlaceholder";

export default function ExplorerPage() {
  return (
    <PhasePlaceholder
      section="Cartography"
      title="Dependency graph"
      icon={<Waypoints size={26} />}
      phase={2}
      description="Every file and every import, drawn as a graph you can click through."
      bullets={[
        "Files, classes and functions extracted from Python source",
        "Import and call edges, each linked to the line that created it",
        "Hot files: the load-bearing modules most of the code depends on",
      ]}
    />
  );
}

import { Sparkles } from "lucide-react";
import { PhasePlaceholder } from "@/components/ui/PhasePlaceholder";

export default function InvestigationsPage() {
  return (
    <PhasePlaceholder
      section="AI"
      title="Investigations"
      icon={<Sparkles size={26} />}
      phase={4}
      description="Agents read the evidence and explain the impact of a change in plain language."
      bullets={[
        "Live timeline of each agent step",
        "Every finding cites the code it is based on",
        "A final impact report you can export",
      ]}
    />
  );
}

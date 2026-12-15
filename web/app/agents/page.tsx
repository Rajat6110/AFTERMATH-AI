import { Bot } from "lucide-react";
import { PhasePlaceholder } from "@/components/ui/PhasePlaceholder";

export default function AgentsPage() {
  return (
    <PhasePlaceholder
      section="System"
      title="Agents"
      icon={<Bot size={26} />}
      phase={4}
      description="The five agents that investigate a change, and what each one is allowed to read."
      bullets={[
        "Repository analysis, dependency mapping, impact assessment",
        "Test generation and review",
        "Read-only tools; no agent can change your code",
      ]}
    />
  );
}

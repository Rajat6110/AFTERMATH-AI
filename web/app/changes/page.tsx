import { GitCompareArrows } from "lucide-react";
import { PhasePlaceholder } from "@/components/ui/PhasePlaceholder";

export default function ChangesPage() {
  return (
    <PhasePlaceholder
      section="Impact"
      title="Change analysis"
      icon={<GitCompareArrows size={26} />}
      phase={3}
      description="Pick a commit, a branch comparison or a pull request and see what it could break."
      bullets={[
        "Changed functions and classes, not just changed lines",
        "Blast radius: every file that depends on what changed",
        "A risk level that shows the reasons behind it",
      ]}
    />
  );
}

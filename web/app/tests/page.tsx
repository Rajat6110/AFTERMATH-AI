import { FlaskConical } from "lucide-react";
import { PhasePlaceholder } from "@/components/ui/PhasePlaceholder";

export default function TestsPage() {
  return (
    <PhasePlaceholder
      section="Verification"
      title="Tests"
      icon={<FlaskConical size={26} />}
      phase={4}
      description="Existing tests to run and new ones to add, for each analysed change."
      bullets={[
        "Existing tests that cover the blast radius",
        "Generated regression tests with the reason for each",
        "Run approved tests in an isolated container and read the logs",
      ]}
    />
  );
}

import { Card } from "../../components/ui";
import { JobsTable } from "../../components/workspace";
import type { WorkspaceDoc } from "../../lib/workspaceTypes";

export function Tasks({ doc, zone, done }: { doc: WorkspaceDoc; zone: string; done: (message: string) => void }) {
  const finished = doc.jobs.recent.filter((j) => !j.open);
  return (
    <div className="space-y-4">
      <Card accent="#00BFFF" title={`Open (${doc.jobs.open.length})`}>
        <JobsTable jobs={doc.jobs.open} zone={zone} done={done} />
      </Card>
      <Card accent="#00BFFF" title="Recently finished">
        <JobsTable jobs={finished} zone={zone} done={done} />
      </Card>
    </div>
  );
}

import type { ReactNode } from "react";
import { HealthLine } from "../../components/workspace";
import { Badge, Card, Kpi } from "../../components/ui";
import { colourOf } from "../../lib/workspaces";
import type { WorkspaceDoc } from "../../lib/workspaceTypes";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap justify-between gap-2 border-b border-white/5 py-2 text-sm last:border-0">
      <span className="text-ink-dim">{label}</span>
      <span className="text-right">{children}</span>
    </div>
  );
}

export function Overview({ doc }: { doc: WorkspaceDoc }) {
  const p = doc.project;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Kpi label="Open work" value={doc.counts.open} tone={colourOf(p.key)} />
        <Kpi label="In progress" value={doc.counts.in_progress} tone="#895CFF" />
        <Kpi label="Completed" value={doc.counts.completed} tone="#20D98A" />
      </div>
      <Card accent="#00BFFF" title="About this workspace">
        <Row label="Division"><Badge tone={p.division === "personal" ? "violet" : "cyan"}>{p.division || "none"}</Badge></Row>
        <Row label="Site">
          {p.site ? <a className="text-cyan underline" href={p.site} target="_blank" rel="noreferrer">{p.site}</a> : "No site"}
        </Row>
        <Row label="Site health"><HealthLine health={doc.health} /></Row>
        <Row label="Repository">{p.repo || "None"}</Row>
        <Row label="Marketing brand">{p.brand || "None"}</Row>
        <Row label="Objective">{p.objective || "-"}</Row>
        <Row label="Summary">{p.summary || "-"}</Row>
      </Card>
    </div>
  );
}

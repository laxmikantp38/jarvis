import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { PillTabs } from "../components/PillTabs";
import { Card, Empty } from "../components/ui";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import type { AiRegistry, AiUsage } from "../lib/types";
import { AgentModels } from "./ai/AgentModels";
import { Budgets } from "./ai/Budgets";
import { Feedback } from "./ai/Feedback";
import { Models } from "./ai/Models";
import { Providers } from "./ai/Providers";
import { RetiredModels } from "./ai/RetiredModels";
import { Router } from "./ai/Router";
import { Health, Usage } from "./ai/Usage";
import { Capabilities } from "./ai/Capabilities";
import { Voice } from "./ai/Voice";
import { Evaluations } from "./ai/Evaluations";

const TABS = [
  ["router", "Model Providers"],
  ["models", "Model Routing"],
  ["agents", "Agent Config"],
  ["usage", "Usage & Cost"],
  ["budgets", "Budgets"],
  ["feedback", "Feedback"],
  ["providers", "Keys & Providers"],
  ["health", "Health"],
  ["evals", "Evaluations"],
  ["voice", "Voice"],
  ["capabilities", "Capabilities"],
] as const;
type Tab = (typeof TABS)[number][0];

/** Events after which a model was called; anything else waits for the minute poll. */
const MODEL_EVENTS = new Set(["agent.completed", "task.completed", "task.failed"]);

function isTab(value: string | null): value is Tab {
  return TABS.some(([id]) => id === value);
}

export function AiControl() {
  const [params, setParams] = useSearchParams();
  const sub = useParams()["*"]?.split("/")[0] ?? null; // /ai/health opens the Health tab
  const asked = params.get("tab") ?? sub;
  const tab: Tab = isTab(asked) ? asked : "router";
  const { overview, lastEvent } = useLive();
  const registry = useResource<AiRegistry>("/api/ai");
  // Usage and health are read only on their tabs; health may ask a provider what it lists.
  const wantsUsage = tab === "usage" || tab === "health";
  const modelCue = lastEvent && MODEL_EVENTS.has(lastEvent.type) ? lastEvent.id : null;
  const usage = useResource<AiUsage>(wantsUsage ? "/api/ai/usage" : null, modelCue, 60_000);
  const [note, setNote] = useState("");

  const done = (message: string) => {
    setNote(message);
    registry.reload();
    if (wantsUsage) usage.reload();
  };

  const reg = registry.data;
  return (
    <>
    <OfficeBackdrop />
    <div className="space-y-4">
      <PillTabs label="AI Control Center" tabs={TABS} value={tab} onPick={(id) => setParams({ tab: id }, { replace: true })} />
      {note && <p role="status" className="glass px-4 py-2 text-sm text-ok">{note}</p>}
      {registry.error && !reg && (
        <Card title="The AI registry is not available">
          <Empty>{registry.error}. Restart the service.</Empty>
        </Card>
      )}
      {registry.error && reg && <p role="alert" className="text-sm text-warn">Could not refresh: {registry.error}</p>}
      {reg && <RetiredModels reg={reg} done={done} />}
      {reg && tab === "router" && <Router reg={reg} done={done} />}
      {reg && tab === "providers" && <Providers reg={reg} done={done} />}
      {reg && tab === "models" && <Models reg={reg} done={done} />}
      {reg && tab === "agents" && <AgentModels reg={reg} done={done} />}
      {tab === "voice" && <Voice done={done} />}
      {tab === "feedback" && <Feedback />}
      {tab === "budgets" && <Budgets done={done} />}
      {tab === "evals" && <Evaluations zone={overview?.zone ?? "UTC"} />}
      {tab === "capabilities" && <Capabilities zone={overview?.zone ?? "UTC"} done={done} />}
      {wantsUsage && usage.data && tab === "usage" && <Usage usage={usage.data} zone={overview?.zone ?? "UTC"} />}
      {wantsUsage && usage.data && tab === "health" && <Health rows={usage.data.health} />}
      {wantsUsage && !usage.data && usage.error && (
        <Card title="Usage unavailable"><Empty>See the service log. {usage.error}</Empty></Card>
      )}
      {wantsUsage && !usage.data && !usage.error && <p className="text-sm text-ink-dim">Loading...</p>}
    </div>
    </>
  );
}

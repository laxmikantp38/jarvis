import { Action } from "../../components/Action";
import { Table, stamp } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { change } from "../../lib/api";
import { useResource } from "../../lib/resource";
import { STATUS_TONE } from "../../lib/voice";
import type { CapabilityRow } from "../../lib/voice";
import { ICON } from "../command/parts";

/** AI Control Center > Capabilities: what each AI media feature can do on this key right now, and why. */
export function Capabilities({ zone, done }: { zone: string; done: (message: string) => void }) {
  const { data, error, loading, reload } = useResource<{ capabilities: CapabilityRow[] }>("/api/ai/capabilities");
  const rows = data?.capabilities ?? [];
  return (
    <Card
      icon={ICON.chip}
      accent="#895CFF"
      title="Capabilities"
      sub="Checked with cheap live probes; nothing is generated to check."
      aside={
        <Action
          label="Check again"
          done={(message) => { done(message); reload(); }}
          run={async () => {
            const result = await change("POST", "/api/ai/capabilities/check");
            return { ...result, message: result.ok ? "Capabilities checked." : result.message };
          }}
        />
      }
    >
      {error && !data && <Empty>The report is not available. {error}</Empty>}
      {!data && !error && <p className="text-sm text-ink-dim">{loading ? "Checking..." : ""}</p>}
      {data && (
        <Table heads={["Capability", "Status", "Provider", "Model", "Last checked", "Why"]}>
          {rows.map((r) => (
            <tr key={r.id} className="align-top">
              <td className="px-2 py-2 font-semibold">{r.label}</td>
              <td className="px-2 py-2"><Badge tone={STATUS_TONE[r.status] ?? "dim"}>{r.status}</Badge></td>
              <td className="px-2 py-2">{r.provider}</td>
              <td className="px-2 py-2">{r.model}</td>
              <td className="px-2 py-2 whitespace-nowrap">{r.checked_at ? stamp(r.checked_at, zone) : "never"}</td>
              <td className="px-2 py-2 text-xs text-ink-dim">
                {r.reason}
                {r.id === "higgsfield" && r.reason.startsWith("out of credit") && (
                  <span className="mt-1 block">
                    <Action
                      label="I topped it up"
                      done={(message) => { done(message); reload(); }}
                      run={() => change("POST", "/api/studio/higgsfield/topped-up")}
                    />
                  </span>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

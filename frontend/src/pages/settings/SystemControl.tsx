import { useState } from "react";
import { Action } from "../../components/Action";
import { stamp } from "../../components/kit";
import { change } from "../../lib/api";
import { asReport, uptimeText } from "../../lib/health";
import { useResource } from "../../lib/resource";
import { useZone } from "../../lib/zone";

const DANGER = "rounded-lg border border-bad/60 bg-bad/10 px-3 py-1.5 text-sm font-semibold text-bad hover:bg-bad/20 disabled:cursor-not-allowed disabled:opacity-40";

/** Settings > System: the service's own health, the global Pause / Resume, and the Emergency stop. */
export function SystemControl() {
  const zone = useZone();
  const [alarmsToo, setAlarmsToo] = useState(false);
  const [said, setSaid] = useState("");
  const { data, reload } = useResource<unknown>("/api/health", null, 15_000);
  const report = asReport(data);
  const paused = Boolean(report?.paused);
  const finished = (message: string) => {
    setSaid(message);
    reload();
  };
  return (
    <section aria-label="Pause and stop" className="space-y-3">
      <h3 className="text-sm font-semibold">Pause and stop</h3>
      <p className="text-sm text-ink-dim">
        {report
          ? paused
            ? `Paused since ${stamp(report.paused_since, zone)}. The schedule, the marketing run and new jobs are on hold${report.pause_alarms ? ", and alarms too" : "; alarms still ring"}.`
            : `Running${report.uptime_seconds ? ` for ${uptimeText(report.uptime_seconds)}` : ""}, version ${report.version}.`
          : "Checking..."}
      </p>
      <div className="flex flex-wrap items-center gap-3">
        {paused ? (
          <Action
            label="Resume"
            run={() => change("POST", "/api/system/resume")}
            done={finished}
            confirm="Resume the schedule, the marketing run and the team's work?"
          />
        ) : (
          <>
            <Action
              label="Pause everything"
              run={() => change("POST", "/api/system/pause", { pause_alarms: alarmsToo })}
              done={finished}
              confirm={`Pause the schedule, the marketing run and new jobs? Running jobs finish their current step first.${alarmsToo ? " Alarms will be paused too." : " Alarms will still ring."}`}
              disabled={!report}
            />
            <label className="flex items-center gap-2 text-sm text-ink-dim">
              <input type="checkbox" checked={alarmsToo} onChange={(e) => setAlarmsToo(e.target.checked)} />
              Pause alarms too
            </label>
          </>
        )}
        <Action
          label="Emergency stop"
          run={() => change("POST", "/api/system/stop", { confirm: true })}
          done={finished}
          confirm="Emergency stop: pause everything, cancel every open job and silence any ringing alarm. Cancelled jobs cannot be resumed. Continue?"
          className={DANGER}
          disabled={!report}
        />
      </div>
      {said && <p role="status" className="text-sm">{said}</p>}
      {report && (
        <ul className="space-y-1.5 pt-1" aria-label="Health checks">
          {report.checks.map((c) => (
            <li key={c.key} className="flex items-center gap-2.5 text-sm">
              <span aria-hidden className={`h-2.5 w-2.5 rounded-full ${c.status === "ok" ? "bg-ok" : c.status === "warn" ? "bg-warn" : "bg-bad"}`} />
              <span className="w-36 shrink-0">{c.label}</span>
              <span className="min-w-0 text-xs text-ink-dim">{c.reason}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

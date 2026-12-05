import { useCallback, useEffect, useState } from "react";
import { OfficeBackdrop } from "../components/OfficeBackdrop";
import { BUTTON, Table, stamp } from "../components/kit";
import { Badge, Card, Empty } from "../components/ui";
import type { ActivityFilters, ActivityOptions, ActivityPage, Lifecycle } from "../lib/activityTypes";
import { NO_FILTERS } from "../lib/activityTypes";
import { activityUrl, fetchActivity } from "../lib/api";
import { useLive } from "../lib/live";
import { useResource } from "../lib/resource";
import { selectorOptions } from "../lib/workspaces";
import { useZone } from "../lib/zone";
import { Filters } from "./activity/Filters";
import { STATUS_TONE, STATUS_WORD, nameOf, took } from "./activity/parts";
import { TimelineDrawer } from "./activity/TimelineDrawer";

function Row({ row, names, spaces, zone, open }: {
  row: Lifecycle; names: Record<string, string>; spaces: Record<string, string>; zone: string; open: () => void;
}) {
  return (
    <tr className="cursor-pointer hover:bg-white/5" onClick={open}>
      <td className="px-2 py-2"><Badge tone={STATUS_TONE[row.status]}>{STATUS_WORD[row.status] ?? row.status}</Badge></td>
      <td className="whitespace-nowrap px-2 py-2 text-ink-dim">{stamp(row.created_at, zone)}</td>
      <td className="max-w-[22rem] px-2 py-2">
        <button type="button" className="block w-full truncate text-left hover:text-cyan" onClick={(e) => { e.stopPropagation(); open(); }}>
          {row.command?.text || row.title}
        </button>
        {row.command && row.command.text !== row.title && <span className="block truncate text-xs text-ink-dim">{row.title}</span>}
      </td>
      <td className="px-2 py-2 text-ink-dim">{row.project ? spaces[row.project] ?? row.project : "—"}</td>
      <td className="px-2 py-2">{row.members.map((m) => nameOf(names, m)).join(", ")}</td>
      <td className="px-2 py-2 text-xs text-ink-dim">
        {row.models.join(", ") || "—"}
        {row.failed_calls > 0 && <span className="ml-1 text-bad">({row.failed_calls} failed)</span>}
      </td>
      <td className="whitespace-nowrap px-2 py-2 text-ink-dim">{took(row.duration_ms) || "—"}</td>
    </tr>
  );
}

/** Every lifecycle, newest first: command, the jobs it led to, models, tools, QA and the outcome. */
export function Activity() {
  const { workspaces, overview } = useLive();
  const zone = useZone();
  const [filters, setFilters] = useState<ActivityFilters>(NO_FILTERS);
  const [open, setOpen] = useState("");
  const close = useCallback(() => setOpen(""), []);
  const [more, setMore] = useState<Lifecycle[]>([]);
  const [next, setNext] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const query = { ...filters } as unknown as Record<string, string>;
  const url = activityUrl(query);
  const { data, error, loading } = useResource<ActivityPage>(url);
  // The filter choices stay while a new page loads, so a second filter can be picked at once.
  const [options, setOptions] = useState<ActivityOptions>();
  useEffect(() => {
    setMore([]);
    setNext(data?.next ?? "");
    if (data?.options) setOptions(data.options);
  }, [data]);
  const spaces = selectorOptions(workspaces, overview?.projects);
  const spaceName = Object.fromEntries(spaces.map((s) => [s.key, s.name]));
  const rows = [...(data?.lifecycles ?? []), ...more];
  const names = data?.names ?? {};

  const loadMore = async () => {
    setLoadingMore(true);
    try {
      const page = await fetchActivity(query, next);
      setMore((have) => [...have, ...page.lifecycles]);
      setNext(page.next);
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <>
      <OfficeBackdrop />
      <div className="space-y-4">
        <Filters value={filters} options={options} workspaces={spaces} onChange={setFilters} />
        <Card title="Lifecycles" sub="One row per piece of work, from the command to the outcome">
          {error && <p role="alert" className="mb-2 text-sm text-warn">{error}</p>}
          {!data ? (
            <Empty>{loading ? "Loading..." : "Could not load the activity log."}</Empty>
          ) : rows.length === 0 ? (
            <Empty>Nothing matches these filters.</Empty>
          ) : (
            <Table heads={["Status", "When", "Command or task", "Workspace", "Employees", "Models", "Took"]}>
              {rows.map((row) => (
                <Row key={row.job_id} row={row} names={names} spaces={spaceName} zone={zone} open={() => setOpen(row.job_id)} />
              ))}
            </Table>
          )}
          {next && (
            <div className="mt-3 flex justify-center">
              <button type="button" className={BUTTON} disabled={loadingMore} onClick={() => void loadMore()}>
                {loadingMore ? "Loading..." : "Load older"}
              </button>
            </div>
          )}
        </Card>
      </div>
      {open && <TimelineDrawer id={open} zone={zone} close={close} />}
    </>
  );
}

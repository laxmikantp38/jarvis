import { useEffect, useMemo, useState } from "react";
import { useLive } from "./live";
import { READ_CHANGED, inWorkspace, loadRead, unreadOf } from "./notify";
import { useResource } from "./resource";
import type { Feed } from "./workTypes";

/**
 * What the bell shows: unread notifications (the Notifications page's own rule and per-browser
 * read store, for the selected workspace) plus approvals waiting on the owner.
 */
export function useBellCount(): { unread: number; approvals: number; total: number } {
  const { overview, project } = useLive();
  const { data } = useResource<Feed>("/api/notifications?limit=200", overview?.last_event_id ?? 0, 60_000);
  const [read, setRead] = useState(loadRead);
  useEffect(() => {
    const again = () => setRead(loadRead());
    window.addEventListener(READ_CHANGED, again);
    window.addEventListener("storage", again);
    return () => {
      window.removeEventListener(READ_CHANGED, again);
      window.removeEventListener("storage", again);
    };
  }, []);
  const items = data?.items;
  const unread = useMemo(() => unreadOf(read, (items ?? []).filter((i) => inWorkspace(i, project))), [read, items, project]);
  const approvals = overview?.kpis.approvals ?? 0;
  return { unread, approvals, total: unread + approvals };
}

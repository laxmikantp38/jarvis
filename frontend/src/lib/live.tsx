import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { fetchEventTypes, fetchOverview, getJson, openStream } from "./api";
import { debounceMax } from "./debounce";
import { ALL, rememberProject, rememberedProject } from "./filter";
import { createLoader } from "./loader";
import { oneAtATime } from "./oneAtATime";
import { TALKING_EVENT, onTalkingEvent } from "./talking";
import { VOICE_EVENT, fetchVoiceLive, onVoiceEvent } from "./useHandsFree";
import type { LiveEvent, Overview, ProjectRef } from "./types";

interface Live {
  overview: Overview | null;
  /** The workspaces the selector and the sidebar list, from /api/projects, in the owner's order. */
  workspaces: ProjectRef[];
  /** Each workspace's last site check (HTTP status and time), from /api/workspaces. Empty until known. */
  checks: SiteCheck[];
  /** The running version, from /api/settings/summary ("" until known). */
  version: string;
  error: string;
  connected: boolean;
  project: string;
  setProject: (key: string) => void;
  /** Newest event seen on the stream; changes whenever something happens. */
  lastEvent: LiveEvent | null;
  refresh: () => void;
}

/** One workspace's site check as the server last made it. */
export interface SiteCheck {
  key: string;
  ok: boolean;
  status: number;
  ms: number;
}

const Context = createContext<Live | null>(null);
const POLL_MS = 30_000;
const SETTLE_MS = 250;
const MAX_WAIT_MS = 1000;
const RETRY_MS = 3000;

export function LiveProvider({ children }: { children: ReactNode }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [workspaces, setWorkspaces] = useState<ProjectRef[]>([]);
  const [checks, setChecks] = useState<SiteCheck[]>([]);
  const [version, setVersion] = useState("");
  const [connected, setConnected] = useState(false);
  const [project, choose] = useState<string>(() => rememberedProject());
  const [lastEvent, setLastEvent] = useState<LiveEvent | null>(null);
  const selected = useRef(project);
  const latestId = useRef(0);

  const load = useMemo(
    () =>
      createLoader({
        fetchOverview,
        getProject: () => selected.current,
        onData: (body) => {
          latestId.current = body.last_event_id;
          setOverview(body);
          setError("");
        },
        onError: setError,
        onProjectCorrected: (key) => {
          selected.current = key; // a project that no longer exists falls back to all
          choose(key);
          rememberProject(key);
        },
      }),
    [],
  );

  const reload = useMemo(() => oneAtATime(load), [load]);
  const refresher = useMemo(() => debounceMax(() => void reload(), SETTLE_MS, MAX_WAIT_MS), [reload]);
  const refresh = useCallback(() => refresher.call(), [refresher]);

  const setProject = useCallback(
    (key: string) => {
      selected.current = key;
      choose(key);
      rememberProject(key);
      void load();
    },
    [load],
  );

  useEffect(() => {
    getJson<{ projects?: ProjectRef[] }>("/api/projects")
      .then((body) => setWorkspaces((body.projects ?? []).map((p) => ({ key: p.key, name: p.name }))))
      .catch(() => setWorkspaces([]));
  }, []);

  useEffect(() => {
    let live = true;
    const read = () =>
      getJson<{ workspaces?: { key: string; health?: { ok: boolean; status: number; ms: number } | null }[] }>("/api/workspaces")
        .then((body) => {
          if (!live) return;
          const found = (body.workspaces ?? []).flatMap((w) => (w.health && typeof w.health.ok === "boolean" ? [{ key: w.key, ok: w.health.ok, status: w.health.status, ms: w.health.ms }] : []));
          setChecks(found);
        })
        .catch(() => undefined);
    void read();
    const timer = window.setInterval(() => void read(), 60_000);
    getJson<{ system?: { rows?: { label: string; value: unknown }[] } }>("/api/settings/summary")
      .then((body) => {
        const row = body.system?.rows?.find((r) => r.label === "Version");
        if (live && row && typeof row.value === "string") setVersion(row.value);
      })
      .catch(() => undefined);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let closed = false;
    let stop: (() => void) | undefined;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let first = true;

    // Subscribe from the snapshot's own event id, so nothing between the two is missed.
    const subscribe = async (after: number) => {
      try {
        const types = await fetchEventTypes();
        if (closed) return;
        stop = openStream({
          types,
          after,
          onEvent: (event) => {
            if (event.type === TALKING_EVENT) {
              onTalkingEvent(event.data);
              return;
            }
            if (event.type === VOICE_EVENT) {
              onVoiceEvent(event.data); // many a second while speaking: never re-render or reload the page
              return;
            }
            if (event.type === "system.health_changed") void fetchVoiceLive(); // the power switch: grey or not
            setLastEvent(event);
            refresher.call();
          },
          onStatus: setConnected,
          onGap: () => refresher.call(),
        });
      } catch {
        setConnected(false);
        if (!closed) retry = setTimeout(() => void subscribe(after), RETRY_MS);
      }
    };

    const start = async () => {
      await reload();
      if (closed || !first) return;
      first = false;
      void subscribe(latestId.current);
    };
    void start();
    const poll = window.setInterval(() => void reload(), POLL_MS);
    return () => {
      closed = true;
      window.clearInterval(poll);
      clearTimeout(retry);
      refresher.cancel();
      stop?.();
    };
  }, [reload, refresher]);

  const value = useMemo(
    () => ({ overview, workspaces, checks, version, error, connected, project, setProject, lastEvent, refresh }),
    [overview, workspaces, checks, version, error, connected, project, setProject, lastEvent, refresh],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useLive(): Live {
  const value = useContext(Context);
  if (!value) throw new Error("useLive outside LiveProvider");
  return value;
}

export { ALL };

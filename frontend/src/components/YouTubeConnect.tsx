import { useCallback, useEffect, useState } from "react";
import { change, getJson } from "../lib/api";
import { Action } from "./Action";
import { BUTTON } from "./kit";
import { Badge } from "./ui";

/** What /api/oauth/youtube/status answers. Never a token. */
export interface YouTubeStatus {
  brand: string;
  configured: boolean;
  has_token: boolean;
  channel_id: string;
  channel_title: string;
  healthy: boolean | null;
  problem: string;
  checked_at: string | null;
  start_url: string;
}

/** The desktop window's bridge (pywebview); absent in a browser tab. */
interface DesktopBridge {
  pywebview?: { api?: { open_external?: (url: string) => Promise<boolean> } };
}

/**
 * Google's sign-in: in a browser tab, a new tab on /start (which redirects to Google); in the
 * desktop window, the system browser, because Google refuses sign-in inside an embedded view.
 */
export async function openYouTubeSignIn(brand: string, startUrl: string): Promise<string> {
  const open = (window as unknown as DesktopBridge).pywebview?.api?.open_external;
  if (!open) {
    window.open(startUrl, "_blank", "noopener");
    return "Google's sign-in opened in a new tab. Come back here when it says connected.";
  }
  const begun = await change("POST", "/api/oauth/youtube/begin", { brand });
  const url = typeof begun.body.url === "string" ? begun.body.url : "";
  if (!begun.ok || !url) return begun.message;
  return (await open(url))
    ? "Google's sign-in opened in your browser. Come back here when it says connected."
    : "The sign-in could not be opened.";
}

/** A brand's YouTube channel: who it is, whether it works, and Connect / Reconnect / Disconnect. */
export function YouTubeConnect({ brand, done }: { brand: string; done: (message: string) => void }) {
  const [status, setStatus] = useState<YouTubeStatus | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    getJson<YouTubeStatus>(`/api/oauth/youtube/status?brand=${encodeURIComponent(brand)}`)
      .then((s) => { setStatus(s); setError(""); })
      .catch((e: Error) => setError(e.message));
  }, [brand]);
  useEffect(load, [load]);
  if (error) return <span className="text-xs text-bad">{error}</span>;
  if (!status) return <span className="text-xs text-ink-dim">checking</span>;
  const connected = status.has_token && !!status.channel_id;
  const after = (message: string) => { done(message); load(); };
  return (
    <span className="flex flex-col gap-1.5">
      {connected ? (
        <span className="text-sm">
          {status.channel_title} <span className="text-xs text-ink-dim">({status.channel_id})</span>
        </span>
      ) : (
        <span className="text-xs text-ink-dim">{status.has_token ? "a token is stored, channel not read yet" : "not connected"}</span>
      )}
      {connected && status.healthy === false && (
        <Badge tone="bad">needs reconnecting{status.problem ? `: ${status.problem}` : ""}</Badge>
      )}
      <span className="flex flex-wrap gap-1.5">
        <button type="button" className={BUTTON} onClick={() => void openYouTubeSignIn(brand, status.start_url).then(after)}>
          {status.has_token ? "Reconnect" : "Connect YouTube"}
        </button>
        {status.has_token && (
          <Action
            label="Disconnect"
            confirm="Disconnect YouTube? The stored refresh token is deleted; uploads stop until you connect again."
            run={() => change("POST", "/api/oauth/youtube/disconnect", { brand })}
            done={after}
          />
        )}
        <button type="button" className={BUTTON} onClick={load}>Refresh</button>
      </span>
    </span>
  );
}

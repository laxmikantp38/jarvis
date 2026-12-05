import { useState } from "react";
import type { Change } from "../lib/api";
import { BUTTON } from "./kit";

/** A one-click change with its own busy state (no double fire) and inline error. */
export function Action({ label, run, done, confirm, disabled, why, className = BUTTON }: {
  label: string;
  run: () => Promise<Change>;
  done: (message: string) => void;
  confirm?: string;
  disabled?: boolean;
  why?: string;
  /** Button look; defaults to the plain button. */
  className?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const click = async () => {
    if (busy || (confirm && !window.confirm(confirm))) return;
    setBusy(true);
    setError("");
    const result = await run();
    setBusy(false);
    if (result.ok) done(result.message);
    else setError(result.message);
  };
  return (
    <span className="inline-flex flex-col">
      <button type="button" className={className} disabled={busy || disabled} title={disabled ? why : undefined} onClick={click}>
        {busy ? "Working..." : label}
      </button>
      {error && <span role="alert" className="mt-1 max-w-xs text-xs text-bad">{error}</span>}
    </span>
  );
}

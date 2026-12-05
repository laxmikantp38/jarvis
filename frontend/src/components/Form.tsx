import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import type { Change } from "../lib/api";
import { BUTTON_PRIMARY } from "./kit";

/**
 * A form that shows the server's refusal right under itself and leaves the fields as they
 * were, so a mistake is corrected rather than retyped. Nothing here knows the rules.
 */
export function Form({
  submit, onDone, label, children, className = "", reset,
}: {
  submit: () => Promise<Change>;
  onDone: (message: string) => void;
  label: string;
  children: ReactNode;
  className?: string;
  /** Called after a change was accepted, to clear what was typed (a key must not linger). */
  reset?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const result = await submit();
    setBusy(false);
    if (result.ok) {
      reset?.();
      onDone(result.message);
    } else {
      setError(result.message);
    }
  };

  return (
    <form onSubmit={run} className={className}>
      <div className="flex flex-wrap items-center gap-2">
        {children}
        <button type="submit" disabled={busy} className={BUTTON_PRIMARY}>{busy ? "Working..." : label}</button>
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-bad">{error}</p>}
    </form>
  );
}

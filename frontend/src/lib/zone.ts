import { useLive } from "./live";

export const DEFAULT_ZONE = "Asia/Kolkata";

/** The owner's time zone from the overview, until it arrives the default one. */
export function useZone(): string {
  return useLive().overview?.zone || DEFAULT_ZONE;
}

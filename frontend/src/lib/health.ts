import type { SiteCheck } from "./live";

export interface Health {
  /** Share of real checks passing, 0-100; null when nothing could be checked. */
  percent: number | null;
  passed: number;
  total: number;
  healthy: boolean;
}

/**
 * The system's health from real checks only: the service is online, the live stream is
 * connected, the last refresh worked, and each workspace's site answered its check.
 */
export function systemHealth(input: { online: boolean; connected: boolean; error: string; checks: SiteCheck[] }): Health {
  const results = [input.online, input.connected, !input.error, ...input.checks.map((c) => c.ok)];
  const passed = results.filter(Boolean).length;
  const total = results.length;
  return { percent: total ? Math.round((passed / total) * 100) : null, passed, total, healthy: passed === total };
}

export type CheckStatus = "ok" | "warn" | "fail";

export interface HealthCheck {
  key: string;
  label: string;
  status: CheckStatus;
  reason: string;
}

/** What GET /api/health answers: the service's own checks, each with a short reason. */
export interface HealthReport {
  status: "ok" | "degraded" | "down";
  version: string;
  uptime_seconds: number;
  paused: boolean;
  paused_since: string;
  pause_alarms: boolean;
  checks: HealthCheck[];
  passed: number;
  total: number;
  percent: number;
}

/** A body that really is a report; anything else (an error page, another endpoint's JSON) is ignored. */
export function asReport(body: unknown): HealthReport | null {
  const found = body as Partial<HealthReport> | null;
  return found && Array.isArray(found.checks) && typeof found.percent === "number" ? (found as HealthReport) : null;
}

/** The checks that are not ok, worst first. */
export function failing(report: HealthReport): HealthCheck[] {
  const rank: Record<CheckStatus, number> = { fail: 0, warn: 1, ok: 2 };
  return report.checks.filter((c) => c.status !== "ok").sort((a, b) => rank[a.status] - rank[b.status]);
}

export function uptimeText(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return hours < 48 ? `${hours} h ${minutes % 60} min` : `${Math.floor(hours / 24)} d ${hours % 24} h`;
}

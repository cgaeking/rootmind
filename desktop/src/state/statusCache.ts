import { getStatistics } from "../api/rlm";
import type { RecentDoc, Statistics, StatusResponse } from "../types/api";

/** What the Status screen showed last. */
export interface StatusSnapshot {
  stats?: Statistics;
  status?: StatusResponse;
  recent?: RecentDoc[];
}

// Per backend URL, so numbers of one backend are never shown for another.
// Kept until the app closes: the screen starts with them when it opens again.
const snapshots = new Map<string, StatusSnapshot>();
const running = new Map<string, Promise<Statistics>>();

export function lastStatus(url: string | null): StatusSnapshot {
  return (url && snapshots.get(url)) || {};
}

export function rememberStatus(url: string, part: StatusSnapshot): void {
  snapshots.set(url, { ...snapshots.get(url), ...part });
}

/**
 * Load the statistics of the backend in use, `url`. They are a full database
 * scan, so there is only one request at a time: a second call waits for it.
 */
export function loadStatistics(url: string): Promise<Statistics> {
  const current = running.get(url);
  if (current) return current;
  const request = getStatistics()
    .then((stats) => {
      rememberStatus(url, { stats });
      return stats;
    })
    .finally(() => running.delete(url));
  running.set(url, request);
  return request;
}

/** For tests. */
export function forgetStatus(): void {
  snapshots.clear();
  running.clear();
}

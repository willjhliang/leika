// The connection's running totals, kept by the socket, and the store between
// it and the popout that shows them. Rates, medians and verdicts derive from
// the two latest snapshots.

import { useMemo } from "react";

import { createStore } from "./store";

/** Running totals for one page's connection, across reconnects. */
export interface ConnectionCounters {
  /** The page's clock when this snapshot was taken. */
  atMs: number;
  /** When the current connection opened, or null while it is down. */
  connectedSinceMs: number | null;
  reconnects: number;
  bytesReceived: number;
  bytesSent: number;
  messagesReceived: number;
  messagesSent: number;
  /** Recent round trips, oldest first, measured only while watched. */
  roundTripsMs: number[];
  /** Messages the page tried to send with the socket shut. */
  droppedSends: number;
}

export const emptyCounters = (atMs: number): ConnectionCounters => ({
  atMs,
  connectedSinceMs: null,
  reconnects: 0,
  bytesReceived: 0,
  bytesSent: 0,
  messagesReceived: 0,
  messagesSent: 0,
  roundTripsMs: [],
  droppedSends: 0,
});

/** The middle round trip: one stalled reply should not move it. */
export function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((left, right) => left - right);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1
    ? sorted[middle]
    : (sorted[middle - 1] + sorted[middle]) / 2;
}

/** 100 ms is where a response stops reading as instantaneous (Nielsen); 300 ms
 * is a round trip of ITU-T G.114's 150 ms one-way limit for interactive
 * traffic. */
export function quality(medianMs: number | null): string {
  if (medianMs === null) return "Measuring…";
  return medianMs <= 100 ? "Good" : medianMs <= 300 ? "Fair" : "Poor";
}

const BYTE_UNITS = [
  "byte",
  "kilobyte",
  "megabyte",
  "gigabyte",
  "terabyte",
] as const;

/** Whole bytes, then decimal units to three significant figures, in the
 * reader's locale. */
export function formatBytes(bytes: number): string {
  let unit = 0;
  // What would round to 1000 reads as 1.00 of the next unit.
  for (; bytes >= 999.5 && unit < BYTE_UNITS.length - 1; unit += 1)
    bytes /= 1000;
  return new Intl.NumberFormat(
    undefined,
    unit === 0
      ? // "12 bytes": English shortens a byte only to "byte".
        {
          style: "unit",
          unit: "byte",
          unitDisplay: "long",
          maximumFractionDigits: 0,
        }
      : {
          style: "unit",
          unit: BYTE_UNITS[unit],
          minimumSignificantDigits: 3,
          maximumSignificantDigits: 3,
        },
  ).format(bytes);
}

/** What a reading without a value shows. */
const MISSING = "—";

/** Sub-millisecond round trips are real on localhost, so they keep decimals
 * rather than reading as "0 ms". */
export function formatLatency(ms: number | null): string {
  if (ms === null) return MISSING;
  return ms < 1
    ? `${ms.toFixed(2)} ms`
    : ms < 10
      ? `${ms.toFixed(1)} ms`
      : `${Math.round(ms)} ms`;
}

export function formatDuration(ms: number | null): string {
  if (ms === null) return MISSING;
  const seconds = Math.floor(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  if (seconds < 60) return `${seconds}s`;
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export type ConnectionRow = { label: string; value: string; detail?: string };

/** The connection pane's rows for the latest snapshot against the one before
 * it. `status` stands in for the quality while the socket is not connected. */
export function connectionRows(
  current: ConnectionCounters | null,
  previous: ConnectionCounters | null,
  status: string | null,
): ConnectionRow[] {
  const seconds = current && previous && (current.atMs - previous.atMs) / 1000;
  // A zero interval or a restarted counter gives no rate at all.
  const traffic = (key: "bytesReceived" | "bytesSent") => {
    if (current === null) return { value: MISSING };
    const delta = current[key] - (previous?.[key] ?? 0);
    const rated = seconds !== null && seconds > 0 && delta >= 0;
    const value = rated ? `${formatBytes(delta / seconds)}/s` : MISSING;
    return { value, detail: `(${formatBytes(current[key])} total)` };
  };
  const trips = current?.roundTripsMs ?? [];
  const middle = median(trips);
  const since = current?.connectedSinceMs ?? null;
  const reconnects = current?.reconnects ?? 0;
  const dropped = current?.droppedSends ?? 0;
  const rows: ConnectionRow[] = [
    { label: "Quality", value: status ?? quality(middle) },
    // The last round trip moves first when a link goes bad; the verdict is
    // the median's.
    {
      label: "Latency",
      value: formatLatency(trips.at(-1) ?? null),
      detail: middle === null ? undefined : `(median ${formatLatency(middle)})`,
    },
    { label: "Received", ...traffic("bytesReceived") },
    { label: "Sent", ...traffic("bytesSent") },
    {
      label: "Messages",
      value: current
        ? `${current.messagesReceived} in, ${current.messagesSent} out`
        : MISSING,
    },
    {
      label: "Connected",
      value: formatDuration(
        since === null ? null : Math.max(0, current!.atMs - since),
      ),
      detail:
        reconnects > 0
          ? `(${reconnects} reconnect${reconnects === 1 ? "" : "s"})`
          : undefined,
    },
  ];
  if (dropped > 0)
    rows.push({ label: "Dropped", value: `${dropped} sent while down` });
  return rows;
}

const store = createStore<{
  /** Components asking for measurements; the socket pings only while there
   * are any. */
  watchers: number;
  latest: ConnectionCounters | null;
  previous: ConnectionCounters | null;
}>({ watchers: 0, latest: null, previous: null });

export const connectionStats = {
  store,
  /** Start measuring, and return the function that stops; calling it again
   * does nothing. */
  watch: (): (() => void) => {
    store.set((state) => ({ watchers: state.watchers + 1 }));
    let watching = true;
    return () => {
      if (!watching) return;
      watching = false;
      store.set((state) => ({ watchers: state.watchers - 1 }));
    };
  },
  record: (counters: ConnectionCounters) =>
    store.set((state) => ({ latest: counters, previous: state.latest })),
  /** Drop the snapshots of a connection that is being replaced. */
  forget: () => store.set({ latest: null, previous: null }),
};

export function useConnectionRows(status: string | null): ConnectionRow[] {
  const latest = store((state) => state.latest);
  const previous = store((state) => state.previous);
  return useMemo(
    () => connectionRows(latest, previous, status),
    [latest, previous, status],
  );
}

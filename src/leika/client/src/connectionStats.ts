// The connection's running totals, what they read as, and the store between
// the socket that counts them and the popout that shows them. The socket keeps
// raw totals only; rates, medians and verdicts derive from snapshots.

import { useMemo } from "react";

import { createStore } from "./store";

/** Running totals for one page's connection. */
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
  /** Recent round trips in milliseconds, oldest first, measured only while
   * someone is watching. */
  roundTripsMs: number[];
  /** Messages the page tried to send with the socket shut. */
  droppedSends: number;
}

export function emptyCounters(atMs: number): ConnectionCounters {
  return {
    atMs,
    connectedSinceMs: null,
    reconnects: 0,
    bytesReceived: 0,
    bytesSent: 0,
    messagesReceived: 0,
    messagesSent: 0,
    roundTripsMs: [],
    droppedSends: 0,
  };
}

type ConnectionQuality = "good" | "fair" | "poor" | "unknown";

/** 100 ms is where a response stops reading as instantaneous (Nielsen); 300 ms
 * is a round trip of ITU-T G.114's 150 ms one-way limit for interactive
 * traffic. */
export function qualityOf(medianMs: number | null): ConnectionQuality {
  if (medianMs === null) return "unknown";
  if (medianMs <= 100) return "good";
  if (medianMs <= 300) return "fair";
  return "poor";
}

/** The middle round trip: one stalled reply should not move it. */
export function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((left, right) => left - right);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1
    ? sorted[middle]
    : (sorted[middle - 1] + sorted[middle]) / 2;
}

/** One reading of the connection, ready to display. */
export interface ConnectionReading {
  latencyMs: number | null;
  medianLatencyMs: number | null;
  quality: ConnectionQuality;
  /** Bytes per second, or null until two snapshots exist. */
  downBytesPerSec: number | null;
  upBytesPerSec: number | null;
  bytesReceived: number;
  bytesSent: number;
  messagesReceived: number;
  messagesSent: number;
  connectedForMs: number | null;
  reconnects: number;
  droppedSends: number;
}

/** Read the latest counters against the snapshot before them, if any. */
export function readConnection(
  current: ConnectionCounters,
  previous: ConnectionCounters | null,
): ConnectionReading {
  const elapsedSec =
    previous === null ? 0 : (current.atMs - previous.atMs) / 1000;
  // A zero interval or a restarted counter gives no rate at all.
  const rate = (now: number, before: number): number | null => {
    if (previous === null || elapsedSec <= 0) return null;
    const delta = now - before;
    return delta < 0 ? null : delta / elapsedSec;
  };
  const roundTrips = current.roundTripsMs;
  const medianLatencyMs = median(roundTrips);
  return {
    latencyMs: roundTrips.at(-1) ?? null,
    medianLatencyMs,
    quality: qualityOf(medianLatencyMs),
    downBytesPerSec: rate(current.bytesReceived, previous?.bytesReceived ?? 0),
    upBytesPerSec: rate(current.bytesSent, previous?.bytesSent ?? 0),
    bytesReceived: current.bytesReceived,
    bytesSent: current.bytesSent,
    messagesReceived: current.messagesReceived,
    messagesSent: current.messagesSent,
    connectedForMs:
      current.connectedSinceMs === null
        ? null
        : Math.max(0, current.atMs - current.connectedSinceMs),
    reconnects: current.reconnects,
    droppedSends: current.droppedSends,
  };
}

const BYTE_UNITS = ["B", "kB", "MB", "GB", "TB"];

/** Decimal units, to three significant figures. */
export function formatBytes(bytes: number): string {
  let value = bytes;
  let unit = 0;
  while (value >= 1000 && unit < BYTE_UNITS.length - 1) {
    value /= 1000;
    unit += 1;
  }
  const decimals = unit === 0 || value >= 100 ? 0 : value >= 10 ? 1 : 2;
  return `${value.toFixed(decimals)} ${BYTE_UNITS[unit]}`;
}

export function formatRate(bytesPerSec: number | null): string {
  return bytesPerSec === null ? "--" : `${formatBytes(bytesPerSec)}/s`;
}

/** Sub-millisecond round trips are real on localhost, so they keep decimals
 * rather than reading as "0 ms". */
export function formatLatency(ms: number | null): string {
  if (ms === null) return "--";
  if (ms < 1) return `${ms.toFixed(2)} ms`;
  if (ms < 10) return `${ms.toFixed(1)} ms`;
  return `${Math.round(ms)} ms`;
}

export function formatDuration(ms: number | null): string {
  if (ms === null) return "--";
  const seconds = Math.floor(ms / 1000);
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m`;
}

export const QUALITY_LABELS: Record<ConnectionQuality, string> = {
  good: "Good",
  fair: "Fair",
  poor: "Poor",
  unknown: "Measuring...",
};

const store = createStore<{
  /** Components asking for measurements; the socket pings only while there
   * are any. */
  watchers: number;
  latest: ConnectionCounters | null;
  previous: ConnectionCounters | null;
}>({ watchers: 0, latest: null, previous: null });

export const connectionStats = {
  store,
  /** Start measuring, and return the function that stops. */
  watch: (): (() => void) => {
    store.set((state) => ({ watchers: state.watchers + 1 }));
    return () =>
      store.set((state) => ({ watchers: Math.max(0, state.watchers - 1) }));
  },
  record: (counters: ConnectionCounters): void => {
    store.set((state) => ({ latest: counters, previous: state.latest }));
  },
  /** Drop the snapshots of a connection that is being replaced. */
  forget: (): void => {
    store.set({ latest: null, previous: null });
  },
};

/** The connection as it stands, or null before the first snapshot. */
export function useConnectionReading(): ConnectionReading | null {
  const latest = store((state) => state.latest);
  const previous = store((state) => state.previous);
  return useMemo(
    () => (latest === null ? null : readConnection(latest, previous)),
    [latest, previous],
  );
}

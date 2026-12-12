import { describe, expect, it } from "vitest";

import {
  type ConnectionCounters,
  connectionRows,
  connectionStats,
  emptyCounters,
  formatBytes,
  formatDuration,
  formatLatency,
  median,
  quality,
} from "./connectionStats";

const counters = (overrides: Partial<ConnectionCounters>) => ({
  ...emptyCounters(0),
  ...overrides,
});

/** The rows as "label: value detail" lines. */
const rows = (...args: Parameters<typeof connectionRows>) =>
  Object.fromEntries(
    connectionRows(...args).map(({ label, value, detail }) => [
      label,
      detail === undefined ? value : `${value} ${detail}`,
    ]),
  );

describe("connection readings", () => {
  it("takes the middle round trip, unmoved by one stalled reply", () => {
    expect(median([5, 1, 3])).toBe(3);
    expect(median([1, 2, 3, 4])).toBe(2.5);
    expect(median([10, 12, 11, 4000, 13])).toBe(12);
    expect(median([])).toBeNull();
    const samples = [3, 1, 2];
    median(samples);
    expect(samples).toEqual([3, 1, 2]);
  });

  it.each([
    [100, "Good"],
    [101, "Fair"],
    [300, "Fair"],
    [301, "Poor"],
    // An unmeasured link is not a fast one.
    [null, "Measuring…"],
  ])("reads a %s ms median as %s", (ms, verdict) => {
    expect(quality(ms)).toBe(verdict);
  });

  it.each([
    [formatBytes, 0, "0 bytes"],
    [formatBytes, 1, "1 byte"],
    [formatBytes, 999, "999 bytes"],
    [formatBytes, 1000, "1.00 kB"],
    [formatBytes, 15_400, "15.4 kB"],
    [formatBytes, 999_000, "999 kB"],
    // What rounds to a thousand reads in the next unit.
    [formatBytes, 999_600, "1.00 MB"],
    [formatBytes, 2_500_000, "2.50 MB"],
    // Rounding a localhost link to "0 ms" would read as broken.
    [formatLatency, 0.42, "0.42 ms"],
    [formatLatency, 3.14, "3.1 ms"],
    [formatLatency, 87.6, "88 ms"],
    [formatLatency, null, "—"],
    [formatDuration, 4_000, "4s"],
    [formatDuration, 95_000, "1m 35s"],
    [formatDuration, 7_800_000, "2h 10m"],
    [formatDuration, null, "—"],
  ] as const)("formats with %o: %s as %s", (format, input, text) => {
    expect((format as (value: number | null) => string)(input)).toBe(text);
  });
});

describe("connectionRows", () => {
  const first = counters({
    atMs: 1000,
    bytesReceived: 500,
    bytesSent: 100,
    connectedSinceMs: 0,
  });

  it("shows dashes before the first snapshot, and the status while down", () => {
    expect(rows(null, null, "Inactive")).toEqual({
      Quality: "Inactive",
      Latency: "—",
      Received: "—",
      Sent: "—",
      Messages: "—",
      Connected: "—",
    });
  });

  it("reads totals from one snapshot and rates from two", () => {
    expect(rows(first, null, null)).toMatchObject({
      Quality: "Measuring…",
      Received: "— (500 bytes total)",
      Connected: "1s",
    });
    const second = counters({
      atMs: 3000,
      bytesReceived: 2500,
      bytesSent: 300,
      messagesReceived: 4,
      messagesSent: 2,
      connectedSinceMs: 0,
      reconnects: 1,
      droppedSends: 3,
    });
    expect(rows(second, first, null)).toMatchObject({
      Received: "1.00 kB/s (2.50 kB total)",
      Sent: "100 bytes/s (300 bytes total)",
      Messages: "4 in, 2 out",
      Connected: "3s (1 reconnect)",
      Dropped: "3 sent while down",
    });
  });

  it("refuses a rate over no time or from counters that restarted", () => {
    const sameInstant = counters({ atMs: 1000, bytesReceived: 900 });
    expect(rows(sameInstant, first, null).Received).toBe("— (900 bytes total)");
    const restarted = counters({ atMs: 3000, bytesReceived: 20 });
    expect(rows(restarted, first, null).Received).toBe("— (20 bytes total)");
  });

  it("reports the last round trip beside the median, which sets the verdict", () => {
    const trips = counters({ atMs: 1000, roundTripsMs: [10, 12, 400] });
    expect(rows(trips, null, null)).toMatchObject({
      Quality: "Good",
      Latency: "400 ms (median 12 ms)",
      // No uptime while the connection is down.
      Connected: "—",
    });
  });
});

it("counts each watcher's stop once", () => {
  const stop = connectionStats.watch();
  const other = connectionStats.watch();
  stop();
  stop();
  expect(connectionStats.store.get().watchers).toBe(1);
  other();
  expect(connectionStats.store.get().watchers).toBe(0);
});

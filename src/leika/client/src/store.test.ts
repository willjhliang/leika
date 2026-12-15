import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { createStore, freezableStore } from "./store";

describe("createStore snapshots", () => {
  it("keeps allocating selectors stable across reads of unchanged state", () => {
    const store = createStore({ value: 1 });
    const select = (state: { value: number }) => ({ doubled: state.value * 2 });
    const snapshots: { doubled: number }[] = [];

    function Harness() {
      const [rendered, setRendered] = React.useState(false);
      snapshots.push(store(select));
      if (!rendered) setRendered(true);
      return null;
    }

    renderToStaticMarkup(React.createElement(Harness));
    expect(snapshots.length).toBeGreaterThanOrEqual(2);
    expect(snapshots.at(-1)).toBe(snapshots[0]);
  });

  it("recomputes a selection when its closure changes without a state update", () => {
    const store = createStore({ value: 2 });

    function Harness() {
      const [factor, setFactor] = React.useState(1);
      const selected = store((state) => state.value * factor);
      if (factor === 1) setFactor(3);
      return String(selected);
    }

    expect(renderToStaticMarkup(React.createElement(Harness))).toBe("6");
  });

  it("invalidates a cached selection when the store changes", () => {
    const store = createStore({ value: 1 });
    const select = (state: { value: number }) => ({ doubled: state.value * 2 });
    const snapshots: { doubled: number }[] = [];

    function Harness() {
      const [updated, setUpdated] = React.useState(false);
      snapshots.push(store(select));
      if (!updated) {
        store.set({ value: 3 });
        setUpdated(true);
      }
      return null;
    }

    renderToStaticMarkup(React.createElement(Harness));
    expect(snapshots[0]).toEqual({ doubled: 2 });
    expect(snapshots.at(-1)).toEqual({ doubled: 6 });
    expect(snapshots.at(-1)).not.toBe(snapshots[0]);
  });
});

describe("freezableStore", () => {
  it("reads and notifies nothing new while frozen, then the latest once", () => {
    const store = createStore({ value: 1 });
    const view = freezableStore(store);
    let notified = 0;
    view.subscribe(() => notified++);
    store.set({ value: 2 });
    expect([view.get().value, notified]).toEqual([2, 1]);
    view.freeze(true);
    store.set({ value: 3 });
    store.set({ value: 4 });
    expect([view.get().value, notified]).toEqual([2, 2]);
    // Refreezing takes the state of that moment.
    view.freeze(true);
    expect([view.get().value, notified]).toEqual([4, 3]);
    store.set({ value: 5 });
    view.freeze(false);
    expect([view.get().value, notified]).toEqual([5, 4]);
  });
});

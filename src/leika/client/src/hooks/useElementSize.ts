import * as React from "react";

type Size = { width: number; height: number };
type Observed = { listeners: Set<(size: Size) => void>; size: Size };

const observed = new Map<Element, Observed>();
let observer: ResizeObserver | null = null;

const sameSize = (a: Size, b: Size) =>
  a.width === b.width && a.height === b.height;

function createObserver(): ResizeObserver {
  const instance = new ResizeObserver((entries) => {
    // Ignore a delivery queued by an observer whose last element has left.
    if (observer !== instance) return;
    for (const { target, borderBoxSize } of entries) {
      const record = observed.get(target);
      const [{ inlineSize: width, blockSize: height }] = borderBoxSize;
      const size = { width, height };
      if (record === undefined || sameSize(record.size, size)) continue;
      record.size = size;
      for (const listener of record.listeners) listener(size);
    }
  });
  return instance;
}

/** Report `element`'s border-box size now and whenever it changes. One shared
 * ResizeObserver serves every element, and sizes come from its entries, so a
 * resize frame reads no layout. Returns the unsubscribe function. */
export function observeElementSize(
  element: HTMLElement,
  onSize: (size: Size) => void,
): () => void {
  observer ??= createObserver();
  let record = observed.get(element);
  if (record === undefined) {
    const { width, height } = element.getBoundingClientRect();
    record = { listeners: new Set(), size: { width, height } };
    observed.set(element, record);
    observer.observe(element, { box: "border-box" });
  }
  // A listener per subscription, so the same `onSize` can subscribe twice.
  const listener = (size: Size) => onSize(size);
  record.listeners.add(listener);
  onSize(record.size);
  return () => {
    if (!record.listeners.delete(listener) || record.listeners.size > 0) return;
    observed.delete(element);
    observer!.unobserve(element);
    if (observed.size === 0) {
      observer!.disconnect();
      observer = null;
    }
  };
}

/** Track an element's border-box size: attach `ref` (a stable state setter)
 * to it. The size changes identity only when its dimensions do. */
export function useElementSize<T extends HTMLElement = HTMLDivElement>() {
  const [element, ref] = React.useState<T | null>(null);
  const [size, setSize] = React.useState<Size>({ width: 0, height: 0 });

  React.useLayoutEffect(() => {
    if (element === null) return;
    return observeElementSize(element, (next) =>
      setSize((size) => (sameSize(size, next) ? size : next)),
    );
  }, [element]);

  return { ref, ...size };
}

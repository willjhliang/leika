import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { observeElementSize } from "./useElementSize";

/** A ResizeObserver whose deliveries the test sends with `emit`. */
class TestResizeObserver {
  static instances: TestResizeObserver[] = [];
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
  constructor(private readonly callback: ResizeObserverCallback) {
    TestResizeObserver.instances.push(this);
  }
  emit(target: HTMLElement, inlineSize: number, blockSize: number) {
    const entry = { target, borderBoxSize: [{ inlineSize, blockSize }] };
    this.callback([entry as never], this as never);
  }
}

const element = () =>
  ({
    getBoundingClientRect: vi.fn(() => ({ width: 100, height: 50 })),
  }) as unknown as HTMLElement;

const subscriptions: (() => void)[] = [];
const observe = (target: HTMLElement, onSize = vi.fn()) => {
  subscriptions.push(observeElementSize(target, onSize));
  return subscriptions.at(-1)!;
};

beforeEach(() => {
  TestResizeObserver.instances = [];
  vi.stubGlobal("ResizeObserver", TestResizeObserver);
});
afterEach(() => {
  for (const unsubscribe of subscriptions.splice(0)) unsubscribe();
  vi.unstubAllGlobals();
});

it("measures once, then reports changed border boxes from entries", () => {
  const target = element();
  const onSize = vi.fn();
  observe(target, onSize);
  const [observer] = TestResizeObserver.instances;
  expect(observer.observe).toHaveBeenCalledWith(target, { box: "border-box" });

  // The native first delivery repeats the measured size; hidden hosts report 0.
  for (const width of [100, 101, 101, 102, 0]) observer.emit(target, width, 50);

  const widths = onSize.mock.calls.map(([size]) => size.width);
  expect(widths).toEqual([100, 101, 102, 0]);
  expect(target.getBoundingClientRect).toHaveBeenCalledTimes(1);
});

it("shares one observer, releases it with the last subscriber, and ignores its late deliveries", () => {
  const [first, second] = [element(), element()];
  const unsubscribeFirst = observe(first);
  const unsubscribeAgain = observe(first);
  const unsubscribeSecond = observe(second);
  expect(TestResizeObserver.instances).toHaveLength(1);
  const [released] = TestResizeObserver.instances;
  expect(released.observe).toHaveBeenCalledTimes(2);
  expect(first.getBoundingClientRect).toHaveBeenCalledTimes(1);

  unsubscribeFirst();
  unsubscribeFirst();
  expect(released.unobserve).not.toHaveBeenCalled();
  unsubscribeAgain();
  expect(released.unobserve).toHaveBeenCalledExactlyOnceWith(first);
  expect(released.disconnect).not.toHaveBeenCalled();
  unsubscribeSecond();
  expect(released.disconnect).toHaveBeenCalledTimes(1);

  // A remounted target gets a new observer; the released one may still deliver.
  const onSize = vi.fn();
  observe(first, onSize);
  released.emit(first, 200, 200);
  TestResizeObserver.instances[1].emit(first, 300, 100);
  expect(onSize.mock.calls).toEqual([
    [{ width: 100, height: 50 }],
    [{ width: 300, height: 100 }],
  ]);
});

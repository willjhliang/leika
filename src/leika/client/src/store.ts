import { useCallback, useRef, useSyncExternalStore } from "react";

type Listener = () => void;

export interface ReadableStore<T> {
  /** React hook: subscribe to the whole state, or to a selected slice. */
  (): T;
  <U>(selector: (state: T) => U, equalityFn?: (a: U, b: U) => boolean): U;
  get: () => T;
  subscribe: (listener: Listener) => () => void;
}

export interface Store<T> extends ReadableStore<T> {
  /** Merge a partial state or an updater's result; listeners run only when a
   * field changed. */
  set: (arg: Partial<T> | ((prev: T) => Partial<T>)) => void;
}

/** The React hook reading `get`'s state, re-rendering when `subscribe`'s
 * listeners run and the selected slice changed. */
function readable<T>(
  get: () => T,
  subscribe: (listener: Listener) => () => void,
): ReadableStore<T> {
  function useStore<U>(
    selector?: (state: T) => U,
    equalityFn?: (a: U, b: U) => boolean,
  ): T | U {
    const cache = useRef<{
      state: T;
      selector: typeof selector;
      equalityFn: typeof equalityFn;
      value: U;
    } | null>(null);
    const getSnapshot = () => {
      const state = get();
      if (!selector) return state;
      // React may read a snapshot repeatedly without a store update; a
      // selector that allocates must still return the same value, or
      // useSyncExternalStore renders forever.
      const previous = cache.current;
      if (
        previous !== null &&
        previous.state === state &&
        previous.selector === selector &&
        previous.equalityFn === equalityFn
      )
        return previous.value;
      const next = selector(state);
      const value =
        previous !== null && (equalityFn ?? Object.is)(previous.value, next)
          ? previous.value
          : next;
      cache.current = { state, selector, equalityFn, value };
      return value;
    };
    return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  }
  useStore.get = get;
  useStore.subscribe = subscribe;
  return useStore as ReadableStore<T>;
}

export function createStore<T extends object>(initialState: T): Store<T> {
  let state = initialState;
  const listeners = new Set<Listener>();
  const subscribe = (listener: Listener): (() => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  };
  return Object.assign(
    readable(() => state, subscribe),
    {
      set: (arg: Partial<T> | ((prev: T) => Partial<T>)) => {
        const partial = typeof arg === "function" ? arg(state) : arg;
        const keys = Object.keys(partial) as (keyof T)[];
        if (keys.every((key) => Object.is(state[key], partial[key]))) return;
        state = { ...state, ...partial };
        listeners.forEach((listener) => listener());
      },
    },
  );
}

export interface FreezableStore<T> extends ReadableStore<T> {
  /** Read the store's state as it is now and notify; while `frozen`, keep
   * reading that state and notify nothing, so subscribers do not re-render. */
  freeze: (frozen: boolean) => void;
}

/** A view of `store` that can be frozen, for a subtree that need not follow
 * the store while it is out of sight. */
export function freezableStore<T>(store: ReadableStore<T>): FreezableStore<T> {
  let frozen: { state: T } | null = null;
  const listeners = new Set<Listener>();
  const view = readable(
    () => (frozen === null ? store.get() : frozen.state),
    (listener) => {
      listeners.add(listener);
      const stop = store.subscribe(() => {
        if (frozen === null) listener();
      });
      return () => {
        listeners.delete(listener);
        stop();
      };
    },
  );
  return Object.assign(view, {
    freeze: (value: boolean) => {
      frozen = value ? { state: store.get() } : null;
      listeners.forEach((listener) => listener());
    },
  });
}

/** Values subscribed to one key at a time, so an update re-renders only the
 * components reading the keys it changed. */
export interface KeyedStore<V> {
  /** React hook: subscribe to one key. */
  (key: string): V | undefined;
  get: (key: string) => V | undefined;
  /** Set entries; a key mapped to undefined is deleted. */
  set: (updates: Map<string, V | undefined>) => void;
  clear: () => void;
}

export function createKeyedStore<V>(): KeyedStore<V> {
  const map = new Map<string, V>();
  const listeners = new Map<string, Set<Listener>>();
  const notify = (key: string) =>
    listeners.get(key)?.forEach((listener) => listener());

  function useKeyedStore(key: string): V | undefined {
    const subscribe = useCallback(
      (listener: Listener) => {
        const keyListeners = listeners.get(key) ?? new Set<Listener>();
        listeners.set(key, keyListeners);
        keyListeners.add(listener);
        return () => {
          keyListeners.delete(listener);
          if (keyListeners.size === 0) listeners.delete(key);
        };
      },
      [key],
    );
    const getSnapshot = () => map.get(key);
    return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  }

  useKeyedStore.get = (key: string) => map.get(key);
  useKeyedStore.set = (updates: Map<string, V | undefined>) => {
    const changed: string[] = [];
    for (const [key, value] of updates) {
      if (Object.is(map.get(key), value)) continue;
      if (value === undefined) map.delete(key);
      else map.set(key, value);
      changed.push(key);
    }
    changed.forEach(notify);
  };
  useKeyedStore.clear = () => {
    const keys = [...map.keys()];
    map.clear();
    keys.forEach(notify);
  };
  return useKeyedStore;
}

import React from "react";
import {
  type FreezableStore,
  freezableStore,
  type ReadableStore,
} from "../store";
import type { ViewportState } from "./ViewportState";

/** The page a subtree of the workspace draws. */
export interface ViewportPageScope {
  pageId: string;
  /** Whether the page is the one on screen. */
  active: boolean;
  /** The viewport state as the subtree draws it: live while it is in sight,
   * else as it was when it went out of sight, so hidden content costs no
   * renders. */
  useViewport: ReadableStore<ViewportState>;
}

export const ViewportPageContext =
  React.createContext<ViewportPageScope | null>(null);

export function useViewportPage(): ViewportPageScope {
  const scope = React.use(ViewportPageContext);
  if (scope === null)
    throw new Error("useViewportPage must be used within a viewport page");
  return scope;
}

/** A view of `store` frozen while `frozen`, and refreshed whenever `refresh`
 * changes: out of sight, its subscribers render once with the state of that
 * moment and then not again until it is unfrozen or refreshed. */
export function useFrozenView(
  store: ReadableStore<ViewportState>,
  frozen: boolean,
  refresh?: unknown,
): FreezableStore<ViewportState> {
  const [view] = React.useState(() => freezableStore(store));
  React.useLayoutEffect(() => view.freeze(frozen), [view, frozen, refresh]);
  return view;
}

import { ChevronDownIcon, ChevronUpIcon } from "lucide-react";
import React from "react";

import { motionExceedsThreshold } from "../dragUtils";
import { cn } from "../lib/utils";
import { bindPointerGesture } from "../pointerGesture";
import { PanelHeader } from "./ControlPanel";
import {
  SHEET_HEIGHT,
  SHEET_SETTLE,
  sheetTransform,
  useControlPanel,
  useHoldPanelContents,
  useSheetOpen,
} from "./controlPanelLayout";
import { useSelectedPageHasGui } from "./GuiState";
import { HeaderIconButton } from "./PanelPopouts";

/** A release's speed is read over this last stretch of its drag. */
const VELOCITY_WINDOW_MS = 100;
/** How fast a released sheet slows, per millisecond, in projecting where a
 * flick would come to rest: a native scroll view's normal rate. */
const DECELERATION = 0.998;

/** How far a sheet dragged `overshoot` past an end moves, on a `travel`
 * long track: less the farther it goes, as native scroll views give. */
const rubberBand = (overshoot: number, travel: number) =>
  (overshoot * travel * 0.55) / (travel + 0.55 * overshoot);

/** The phone's control panel: a sheet raised over the canvas, folding to its
 * header with the desktop panel's collapsed state. A finger on the header
 * carries it, its toasts riding its top edge; let go, it settles open or
 * folded by where it was and how fast it was moving, and a tap there folds
 * or unfolds it. Caught while it settles, it stops under the finger. It
 * slides only as the viewer folds it here: a restored fold, or a page
 * without controls, places it at once. */
export default function BottomPanel({
  toasts,
  contents,
}: {
  /** The toasts' viewport, carried on the sheet's top edge. */
  toasts: React.RefObject<HTMLElement | null>;
  /** The element that holds the panel's contents. */
  contents: HTMLElement;
}) {
  const panel = useControlPanel();
  const expanded = !panel.store((layout) => layout.collapsed);
  const hasGui = useSelectedPageHasGui();
  const open = useSheetOpen();
  const sheetRef = React.useRef<HTMLElement>(null);
  const bodyRef = React.useRef<HTMLDivElement>(null);
  const holdContents = useHoldPanelContents(contents);
  const setBody = React.useCallback(
    (body: HTMLDivElement | null) => {
      bodyRef.current = body;
      holdContents(body);
    },
    [holdContents],
  );
  const bodyId = React.useId();
  const label = expanded ? "Collapse controls" : "Expand controls";
  const Chevron = expanded ? ChevronDownIcon : ChevronUpIcon;
  // The gesture in flight, cancelled if the sheet unmounts under it.
  const gesture = React.useRef<(() => void) | null>(null);
  React.useEffect(() => () => gesture.current?.(), []);
  const carried = () =>
    [sheetRef.current, toasts.current].filter((element) => !!element);
  // Set as the viewer folds or unfolds the sheet here.
  const folding = React.useRef(false);
  const fold = (collapsed: boolean) => {
    folding.current = true;
    panel.save({ collapsed });
  };
  // Any other change skips the transitions, which React's commit has not yet
  // started: the next style read computes it without them.
  React.useLayoutEffect(() => {
    if (folding.current) {
      folding.current = false;
      return;
    }
    const elements = [...carried(), bodyRef.current!];
    elements.forEach((element) => (element.style.transition = "none"));
    void sheetRef.current!.offsetHeight;
    elements.forEach((element) => (element.style.transition = ""));
    // `carried` reads refs, which are stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const onHeaderPointerDown = (event: React.PointerEvent<HTMLElement>) => {
    // A mouse or pen keeps the header as it was: only its buttons act.
    if (event.pointerType !== "touch" || !event.isPrimary || !hasGui) return;
    gesture.current?.();
    const sheet = sheetRef.current!;
    const moved = carried();
    const place = (transform: string) =>
      moved.forEach((element) => (element.style.transform = transform));
    const travel = sheet.offsetHeight - event.currentTarget.offsetHeight;
    // Held, it stops where it is on screen, which mid-settle is neither end.
    const from = new DOMMatrixReadOnly(getComputedStyle(sheet).transform).m42;
    moved.forEach((element) =>
      element.setAttribute("data-leika-sheet-held", ""),
    );
    place(`translateY(${from}px)`);
    const pressed: [number, number] = [event.clientX, event.clientY];
    // A tap on one of the header's buttons is the button's.
    const onButton = (event.target as Element).closest("a, button") !== null;
    const samples: [time: number, offset: number][] = [[event.timeStamp, from]];
    let offset = from;
    let dragging = false;

    const end = (release: PointerEvent | null) => {
      detach();
      gesture.current = null;
      const { collapsed } = panel.store.get();
      let folded = collapsed;
      if (release !== null && dragging) {
        // Where the release would carry it, from its speed at the end.
        const recent = samples.filter(
          ([time]) => release.timeStamp - time <= VELOCITY_WINDOW_MS,
        );
        const [first, last] = [recent[0], recent.at(-1)];
        const speed =
          first && last && last[0] > first[0]
            ? (last[1] - first[1]) / (last[0] - first[0])
            : 0;
        folded =
          offset + (speed * DECELERATION) / (1 - DECELERATION) > travel / 2;
      } else if (release !== null && !onButton) folded = !collapsed;
      moved.forEach((element) =>
        element.removeAttribute("data-leika-sheet-held"),
      );
      place(sheetTransform(!folded));
      if (folded !== collapsed) fold(folded);
    };
    const detach = bindPointerGesture(
      ({ clientX, clientY, pointerType, timeStamp }) => {
        if (
          !dragging &&
          !motionExceedsThreshold(pressed, [clientX, clientY], pointerType)
        )
          return;
        dragging = true;
        offset = from + clientY - pressed[1];
        samples.push([timeStamp, offset]);
        place(
          `translateY(${
            offset < 0
              ? -rubberBand(-offset, travel)
              : offset > travel
                ? travel + rubberBand(offset - travel, travel)
                : offset
          }px)`,
        );
      },
      (release, cancelled) => end(cancelled ? null : release),
      event.pointerId,
    );
    gesture.current = () => end(null);
  };

  return (
    <aside
      ref={sheetRef}
      aria-label="Controls"
      className={cn(
        "fixed inset-x-0 bottom-0 z-10 flex flex-col rounded-t-(--leika-panel-radius) panel-surface-card text-sm text-card-foreground shadow-(--leika-shadow-floating)",
        // Its surface runs on below it, which a drag past open lifts.
        "after:absolute after:inset-x-0 after:top-full after:h-[50vh] after:bg-inherit",
        SHEET_SETTLE,
      )}
      style={{ height: SHEET_HEIGHT, transform: sheetTransform(open) }}
      data-leika-bottom-panel
    >
      {/* The header holds buttons of its own, so the fold button is the last
          of them rather than the header itself. */}
      <div
        className="flex h-(--leika-panel-header) shrink-0 touch-none items-center p-3 select-none"
        onPointerDown={onHeaderPointerDown}
      >
        <PanelHeader>
          {hasGui && (
            <HeaderIconButton
              aria-label={label}
              hint={label}
              aria-expanded={expanded}
              aria-controls={bodyId}
              onClick={() => fold(expanded)}
              data-leika-bottom-panel-handle
            >
              <Chevron />
            </HeaderIconButton>
          )}
        </PanelHeader>
      </div>
      {/* Invisible rather than unmounted, so half-typed values survive a
          fold, as on the desktop panel. It shows while a finger holds the
          sheet, and until a fold has settled. Its scroll edge starts in the
          header's padding, as the desktop panel's does. */}
      <div
        ref={setBody}
        id={bodyId}
        className={cn(
          "-mt-1 min-h-0 flex-1 scroll-py-2 overflow-x-hidden overflow-y-auto overscroll-contain px-3 pt-1 pb-3",
          !open &&
            "invisible transition-[visibility] duration-500 in-data-leika-sheet-held:visible motion-reduce:transition-none",
        )}
        data-leika-panel-body
      />
    </aside>
  );
}

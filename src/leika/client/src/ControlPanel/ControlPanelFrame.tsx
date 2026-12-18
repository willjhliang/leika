// The desktop control panel, a card. Docked to an edge it sits in an 8px
// margin there and the canvas gives up that room; dragged out by its header
// it floats over the canvas. Its side edges resize it by a pane divider's
// ticks, dragged or focused and moved with the arrow keys; a header click
// collapses it, and a press held still on the header sends it home at its
// first width. Docked, it collapses into its edge, as it also does when
// resized well past its narrowest. The pointer nearing either edge slides a
// sliver of it into view there, and resting at the edge slides it in over
// the canvas, where a header click docks it on that side; keyboard and touch
// get a button on its own edge instead. Floating, it collapses to its
// header, which away from the pointer fades to Leika's mark, the connection
// status.

import { PanelLeftOpen, PanelRightOpen } from "lucide-react";
import React from "react";
import { flushSync } from "react-dom";

import { motionExceedsThreshold } from "../dragUtils";
import { keyboardMovedFocus } from "../components/ui/keyboardFocus";
import { FLOATING_SURFACE } from "../components/ui/popup";
import { cn } from "../lib/utils";
import { bindPointerGesture, tryCapture, tryRelease } from "../pointerGesture";
import { isFormElement } from "../utils/isFormElement";
import { GRID_DIVISIONS } from "../viewport/layout";
import { PanelHeader } from "./ControlPanel";
import {
  type ControlPanelLayout,
  DOCKED_INSET_PX,
  FLOATING_INSET_PX,
  useControlPanel,
  useHoldPanelContents,
} from "./controlPanelLayout";
import { MAX_CONTROL_WIDTH_PX, MIN_CONTROL_WIDTH_PX } from "./controlWidth";
import { useSelectedPageHasGui } from "./GuiState";
import { RAISED_CONTROL_CLASS } from "./headerControl";
import { HeaderIconButton } from "./PanelPopouts";

type Edge = "left" | "right";
type PointerDown = React.PointerEvent<HTMLElement>;

/** A drag released this close to a canvas edge docks the panel there. */
const EDGE_ZONE_PX = 48;
/** How long a press on the header held still resets the panel, as a long
 * press does. */
const RESET_HOLD_MS = 500;
/** A floating panel keeps this much of its header on the canvas. */
const KEEP_HEADER_PX = 40;
/** A resize always leaves this much of the canvas visible. */
const KEEP_CANVAS_PX = 100;
/** A brief slip off the collapsed header should not hide its controls. */
const AUTOHIDE_DELAY_MS = 1_000;
/** A docked panel resized below this width collapses into its edge, as a
 * sidebar does once dragged well past its narrowest. */
const COLLAPSE_BELOW_PX = MIN_CONTROL_WIDTH_PX / 2;
/** The panel's width steps by one of the pane grid's columns of the canvas,
 * the ticks a pane divider moves by, dragged or by an arrow key; Shift and
 * an arrow key take four, as on a divider. */
const widthStep = (canvas: DOMRect) => canvas.width / GRID_DIVISIONS;
/** The band along either side of the canvas where the pointer, resting while
 * the docked panel is collapsed, slides the panel in from that side: the pane
 * gap and a pane's outer 120px. */
const PEEK_ZONE_PX = 128;
/** The wider band, around that one, where the pointer nearing the edge
 * slides a sliver of the collapsed card into view there, a hint of where it
 * waits; the sliver is the card's inner 16px. */
const HINT_ZONE_PX = 256;
/** How long the pointer rests in either band first, so one crossing the edge
 * on its way out of the window does not bring the panel. */
const PEEK_DELAY_MS = 100;
/** How long the pointer may stray from a peeking panel before it goes. */
const UNPEEK_DELAY_MS = 300;
/** Whether something is open over a peeking card, which freezes the peek
 * until it closes: a popup one of its controls opened, a hint included, a
 * dialog such as a preview, or a system picker the window has handed focus
 * to, such as an upload's file chooser. Once it closes, the pointer decides
 * as though nothing had opened. */
const covered = (card: Element) =>
  card.matches(":has([data-popup-open])") ||
  document.querySelector('[data-slot="dialog-content"]') !== null ||
  !document.hasFocus();
/** Whether focus landing on `target` in a peeking card holds the peek while
 * it stays: focus the keyboard moved there, or a field to type in. Focus a
 * closing popup or dialog hands back to its opener holds nothing. */
const holdsFocus = (target: EventTarget | null) =>
  isFormElement(target) ||
  (target instanceof Element && keyboardMovedFocus(target));
/** Controls in the band, such as an edge pane's title and zoom, keep the
 * pointer's rest for themselves. */
const CONTROL =
  "a, button, input, select, textarea, [role=button], [data-viewport-pane-handle]";

const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(high, value));

/** Whether a collapsed card has been away from the pointer long enough to
 * fade. Native events follow the physical card, so moving into a portaled
 * menu counts as leaving; moves and presses reveal a card dragged under the
 * pointer without an enter event. CSS keeps open popouts and keyboard focus
 * visible after the timer. */
function useIdle(
  card: React.RefObject<HTMLElement | null>,
  collapsed: boolean,
) {
  const [idle, setIdle] = React.useState(false);
  React.useEffect(() => {
    setIdle(false);
    const element = card.current;
    if (!collapsed || element === null) return;
    let timer: number | undefined;
    const reveal = () => {
      window.clearTimeout(timer);
      setIdle(false);
    };
    const leave = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setIdle(true), AUTOHIDE_DELAY_MS);
    };
    const listening = new AbortController();
    const { signal } = listening;
    for (const type of ["pointerenter", "pointermove", "pointerdown"])
      element.addEventListener(type, reveal, { signal });
    element.addEventListener("pointerleave", leave, { signal });
    // A collapsed panel restored away from the pointer also hides.
    if (!element.matches(":hover")) leave();
    return () => {
      window.clearTimeout(timer);
      listening.abort();
    };
  }, [card, collapsed]);
  return idle;
}

/** Where across the window a pointer event is, one in a frame on the page
 * included, whose own coordinates start at the frame's corner. */
function windowX(event: PointerEvent) {
  const frame = event.view === window ? null : event.view?.frameElement;
  return (frame?.getBoundingClientRect().left ?? 0) + event.clientX;
}

/** The side of `canvas` a pointer nears within its hint band, if any, and
 * whether it rests in that side's peek band, off the band's controls: a
 * mouse or pen with no button held. */
function edgeZone(
  event: PointerEvent,
  canvas: Element,
): { side: Edge; peek: boolean } | null {
  if (event.pointerType === "touch" || event.buttons !== 0) return null;
  const x = windowX(event);
  const { left, right } = canvas.getBoundingClientRect();
  const inset = Math.min(x - left, right - x);
  if (inset >= HINT_ZONE_PX) return null;
  // A frame's elements are not this window's `Element`s.
  const target = event.target as Partial<Element> | null;
  return {
    side: x - left <= right - x ? "left" : "right",
    peek: inset < PEEK_ZONE_PX && !target?.closest?.(CONTROL),
  };
}

/** How a collapsed docked panel shows from the side it waits off: peeking
 * over the canvas, or only a sliver of it, or neither. */
type PeekView = { side: Edge; peeking: boolean; sliver: boolean };
const away = (side: Edge): PeekView => ({
  side,
  peeking: false,
  sliver: false,
});

/** Where a collapsed docked panel waits, off the side it last showed on or
 * else its own, and how it shows there: a sliver while the pointer has been
 * in that side's hint band for a moment, and peeking over the canvas from
 * when the pointer has rested in either side's peek band for a moment until
 * it has been off both that band and the card for a moment. Something open
 * over a peek (`covered`) freezes it, as does a press that began on the card
 * until it is released, and focus that holds (`holdsFocus`) keeps it. To show
 * on the other side, it crosses there unseen first. */
function usePeek(
  card: React.RefObject<HTMLElement | null>,
  stowed: boolean,
  home: Edge,
): PeekView {
  const [view, setView] = React.useState(() => away(home));
  React.useEffect(() => {
    setView(away(home));
    const element = card.current;
    if (!stowed || element === null) return;
    let current = away(home);
    const show = (next: PeekView) => {
      current = next;
      setView(next);
    };
    // The sides whose peek band and hint band the pointer is in.
    let band: Edge | null = null;
    let nearing: Edge | null = null;
    let timer: number | undefined;
    let sliverTimer: number | undefined;
    const wait = (ms: number, then: () => void) => {
      window.clearTimeout(timer);
      timer = window.setTimeout(then, ms);
    };
    const near = () => element.matches(":hover") || band === current.side;
    /** Move the hidden card to `side`, unseen, without the slide. */
    const cross = (side: Edge) => {
      if (side === current.side) return;
      element.style.transition = "none";
      flushSync(() => show(away(side)));
      element.getBoundingClientRect();
      element.style.transition = "";
    };
    // Whether focus that landed in the card holds it; focus leaving drops it.
    let focusHeld = false;
    // Whether a press that began on the card is still down: selecting text
    // past its edge, or a plot's drag, which covers the page, moves off it.
    let pressed = false;
    const check = () => {
      if (focusHeld || pressed || covered(element))
        wait(UNPEEK_DELAY_MS, check);
      else if (!near()) {
        // A pointer resting in a band then peeks again once it moves.
        band = null;
        show({ ...current, peeking: false, sliver: nearing === current.side });
      }
    };
    const enter = (next: Edge | null) => {
      if (next === band) return;
      band = next;
      if (current.peeking) {
        if (near()) window.clearTimeout(timer);
        else wait(UNPEEK_DELAY_MS, check);
      } else if (next === null) window.clearTimeout(timer);
      else {
        cross(next);
        wait(PEEK_DELAY_MS, () =>
          show({ side: next, peeking: true, sliver: false }),
        );
      }
    };
    const approach = (next: Edge | null) => {
      if (next === nearing) return;
      nearing = next;
      window.clearTimeout(sliverTimer);
      if (current.peeking) return;
      if (next === null) {
        if (current.sliver) show({ ...current, sliver: false });
        return;
      }
      sliverTimer = window.setTimeout(() => {
        if (current.peeking) return;
        cross(next);
        show({ side: next, peeking: false, sliver: true });
      }, PEEK_DELAY_MS);
    };
    const listening = new AbortController();
    const { signal } = listening;
    const moved = (event: PointerEvent) => {
      const zone = edgeZone(event, element.parentElement!);
      enter(zone?.peek ? zone.side : null);
      approach(zone?.side ?? null);
    };
    // Leaving a window, out of it or into a frame, leaves the bands until a
    // move says where the pointer is.
    const out = ({ relatedTarget }: PointerEvent) => {
      if (
        relatedTarget === null ||
        (relatedTarget as Node).nodeName === "IFRAME"
      ) {
        enter(null);
        approach(null);
      }
    };
    const hear = (target: Window) => {
      // Captured, so content that stops a move's propagation still shows it.
      target.addEventListener("pointermove", moved, {
        signal,
        passive: true,
        capture: true,
      });
      target.addEventListener("pointerout", out, { signal });
    };
    // The window hears nothing over a frame, but a frame on Leika's own
    // origin, such as a Viser scene it proxies, can be heard inside; each
    // load brings it a new document.
    const hearFrame = (frame: HTMLIFrameElement) => {
      if (frame.contentDocument !== null) hear(frame.contentWindow!);
    };
    hear(window);
    for (const frame of document.querySelectorAll("iframe")) hearFrame(frame);
    document.addEventListener(
      "load",
      ({ target }) => target instanceof HTMLIFrameElement && hearFrame(target),
      { signal, capture: true },
    );
    element.addEventListener(
      "pointerenter",
      () => current.peeking && window.clearTimeout(timer),
      { signal },
    );
    element.addEventListener(
      "pointerleave",
      () => current.peeking && wait(UNPEEK_DELAY_MS, check),
      { signal },
    );
    element.addEventListener("pointerdown", () => (pressed = true), {
      signal,
    });
    // Released anywhere, it lets the pointer decide, as leaving the card does.
    for (const type of ["pointerup", "pointercancel"])
      window.addEventListener(
        type,
        () => {
          if (!pressed) return;
          pressed = false;
          if (current.peeking && !near()) wait(UNPEEK_DELAY_MS, check);
        },
        { signal, capture: true },
      );
    element.addEventListener(
      "focusin",
      ({ target }) => (focusHeld = holdsFocus(target)),
      { signal },
    );
    element.addEventListener("focusout", () => (focusHeld = false), {
      signal,
    });
    return () => {
      window.clearTimeout(timer);
      window.clearTimeout(sliverTimer);
      listening.abort();
    };
  }, [card, stowed, home]);
  return stowed ? view : away(home);
}

export function ControlPanelFrame({ contents }: { contents: HTMLElement }) {
  const panel = useControlPanel();
  const layout = panel.store();
  const hasGui = useSelectedPageHasGui();
  const holdContents = useHoldPanelContents(contents);
  const cardRef = React.useRef<HTMLElement>(null);
  const docked = layout.placement !== "floating";
  // Collapsed, a docked panel is out of the window until it peeks; a
  // floating one keeps its header, which fades while idle.
  const stowed = docked && layout.collapsed;
  const idle = useIdle(cardRef, layout.collapsed && !docked);
  const home: Edge = layout.placement === "right" ? "right" : "left";
  const peek = usePeek(cardRef, stowed, home);
  // A keyboard toggle of a docked panel hands focus between the header and
  // the edge's button, so it is not lost with whichever one hides.
  const focusToggle = React.useRef(false);
  const foldRef = React.useRef<HTMLSpanElement>(null);
  const revealRef = React.useRef<HTMLButtonElement>(null);
  React.useEffect(() => {
    if (focusToggle.current) (stowed ? revealRef : foldRef).current?.focus();
    focusToggle.current = false;
  }, [stowed]);
  const toggle = React.useCallback(
    (collapsed: boolean) => {
      focusToggle.current = panel.store.get().placement !== "floating";
      panel.save({ collapsed });
    },
    [panel],
  );
  // Kept while the panel moves or resizes, so the header skips those renders.
  const fold = React.useMemo(
    () => ({
      collapsed: layout.collapsed,
      onToggle: () => toggle(!layout.collapsed),
      ref: foldRef,
    }),
    [layout.collapsed, toggle],
  );
  const [dropEdge, setDropEdge] = React.useState<Edge | null>(null);
  // A floating panel keeps its header on the canvas.
  const floatingTop = `clamp(0px, ${layout.top}px, calc(100% - ${KEEP_HEADER_PX}px))`;
  // The gesture in flight, cancelled if the panel unmounts under it.
  const gesture = React.useRef<(() => void) | null>(null);
  React.useEffect(() => () => gesture.current?.(), []);

  /** Follow one pointer until it lifts, from the geometry it started on.
   * Escape or a lost pointer restores the layout it started from. */
  const follow = (
    event: PointerDown,
    onMove: (move: PointerEvent, start: DOMRect, canvas: DOMRect) => void,
    onRelease: () => void,
  ) => {
    gesture.current?.();
    const { currentTarget: element, pointerId } = event;
    const before = panel.store.get();
    const card = cardRef.current!;
    const start = card.getBoundingClientRect();
    const canvas = card.parentElement!.getBoundingClientRect();
    // Captured so the gesture keeps its moves over pane iframes.
    tryCapture(element, pointerId);
    const end = (cancelled: boolean) => {
      detach();
      tryRelease(element, pointerId);
      gesture.current = null;
      setDropEdge(null);
      if (cancelled) panel.preview(before);
      else onRelease();
    };
    const detach = bindPointerGesture(
      (move) => onMove(move, start, canvas),
      (_event, cancelled) => end(cancelled),
      pointerId,
    );
    gesture.current = () => end(true);
  };

  const onHeaderPointerDown = (event: PointerDown) => {
    // Events from portaled popups bubble through React to the header, and a
    // press on one of its controls is the control's.
    const target = event.target as Element;
    if (
      event.button !== 0 ||
      !event.currentTarget.contains(target) ||
      target.closest("a, button")
    )
      return;
    // A handle: no text selection, and focus stays put.
    event.preventDefault();
    const pressed: [number, number] = [event.clientX, event.clientY];
    const { width, collapsed } = panel.store.get();
    // A peeking panel dragged away comes out whole.
    const whole = stowed ? { collapsed: false } : {};
    let dragging = false;
    let edge: Edge | null = null;
    // The callbacks run on later events, once `hold` is set below.
    follow(
      event,
      ({ clientX, clientY, pointerType }, card, canvas) => {
        if (
          !dragging &&
          !motionExceedsThreshold(pressed, [clientX, clientY], pointerType)
        )
          return;
        dragging = true;
        window.clearTimeout(hold);
        edge =
          clientX - canvas.left < EDGE_ZONE_PX
            ? "left"
            : canvas.right - clientX < EDGE_ZONE_PX
              ? "right"
              : null;
        setDropEdge(edge);
        panel.preview({
          ...whole,
          placement: "floating",
          right: clamp(
            canvas.right - card.right - (clientX - pressed[0]),
            0,
            canvas.width - width,
          ),
          top: clamp(
            card.top - canvas.top + (clientY - pressed[1]),
            0,
            canvas.height - KEEP_HEADER_PX,
          ),
        });
      },
      () => {
        window.clearTimeout(hold);
        if (dragging) panel.save(edge === null ? {} : { placement: edge });
        // A peek docks on the side it came from.
        else if (stowed) panel.save({ collapsed: false, placement: peek.side });
        else panel.save({ collapsed: !collapsed });
      },
    );
    // Held still, the press ends there and returns the panel to where and
    // how wide it first was, open; one cancelled first leaves it be.
    const pressing = gesture.current;
    const hold = window.setTimeout(() => {
      if (gesture.current !== pressing) return;
      pressing?.();
      panel.reset();
    }, RESET_HOLD_MS);
  };

  /** The layout that moves the `side` edge to give the panel `wanted`
   * width, as far as the canvas allows. */
  const resized = (
    side: Edge,
    wanted: number,
    card: DOMRect,
    canvas: DOMRect,
  ): Partial<ControlPanelLayout> => {
    const maxWidth = clamp(
      canvas.width - KEEP_CANVAS_PX,
      MIN_CONTROL_WIDTH_PX,
      MAX_CONTROL_WIDTH_PX,
    );
    const step = widthStep(canvas);
    const width = clamp(
      Math.round(wanted / step) * step,
      MIN_CONTROL_WIDTH_PX,
      maxWidth,
    );
    // A floating panel is placed by its right edge.
    if (side === "right" && !docked) {
      const right = canvas.right - card.right - (width - card.width);
      return { width, right: Math.max(0, right) };
    }
    return docked ? { width, collapsed: false } : { width };
  };

  const onResizePointerDown = (side: Edge) => (event: PointerDown) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const pressedX = event.clientX;
    const before = panel.store.get().width;
    follow(
      event,
      ({ clientX }, card, canvas) => {
        const delta = side === "left" ? pressedX - clientX : clientX - pressedX;
        // Docked, dragging well past the narrowest width collapses the panel,
        // keeping its width for its return; dragging back out restores it.
        if (docked && before + delta < COLLAPSE_BELOW_PX)
          return panel.preview({ width: before, collapsed: true });
        panel.preview(resized(side, before + delta, card, canvas));
      },
      () => panel.save(),
    );
  };

  const onResizeKeyDown =
    (side: Edge) => (event: React.KeyboardEvent<HTMLElement>) => {
      const direction =
        event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0;
      if (direction === 0 || gesture.current !== null) return;
      event.preventDefault();
      const card = cardRef.current!;
      const canvas = card.parentElement!.getBoundingClientRect();
      const step = widthStep(canvas) * (event.shiftKey ? 4 : 1);
      const delta = (side === "left" ? -direction : direction) * step;
      const { width } = panel.store.get();
      // Docked, a step narrower than the narrowest collapses the panel into
      // its edge, and focus moves to the button that brings it back.
      if (docked && delta < 0 && width <= MIN_CONTROL_WIDTH_PX)
        return toggle(true);
      panel.save(
        resized(side, width + delta, card.getBoundingClientRect(), canvas),
      );
    };

  return (
    <>
      {dropEdge !== null && (
        // Where the panel docks if released here: the docked card's box.
        <div
          aria-hidden="true"
          data-leika-dock-preview={dropEdge}
          className="pointer-events-none absolute z-5 rounded-(--leika-panel-radius) bg-foreground/5 ring-1 ring-(--leika-hairline) ring-inset motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-150"
          style={{
            top: DOCKED_INSET_PX,
            bottom: DOCKED_INSET_PX,
            [dropEdge]: DOCKED_INSET_PX,
            width: layout.width,
          }}
        />
      )}
      {stowed && (
        <RevealButton
          ref={revealRef}
          edge={home}
          onClick={() => toggle(false)}
        />
      )}
      <aside
        ref={cardRef}
        aria-label="Controls"
        data-testid="control-panel"
        data-leika-placement={layout.placement}
        data-leika-collapsed={layout.collapsed || undefined}
        data-leika-idle={(layout.collapsed && idle) || undefined}
        data-leika-peek={(peek.peeking && peek.side) || undefined}
        data-leika-sliver={
          (!peek.peeking && peek.sliver && peek.side) || undefined
        }
        className={cn(
          // The body row scrolls within the panel's height, and the column
          // shrinks below its contents so long labels truncate. Docked,
          // floating or peeking, it is the same card: docked, beside the
          // panes and raised as they are; otherwise above the canvas.
          "leika-control-panel absolute z-10 grid max-w-full grid-cols-1 grid-rows-[auto_minmax(0,1fr)] panel-surface-card text-sm text-foreground",
          docked && !stowed
            ? "rounded-(--leika-panel-radius) shadow-(--leika-shadow-raised)"
            : FLOATING_SURFACE,
          // Stowed, it waits past an edge, invisible but mounted so
          // half-typed values survive; it slides its inner 16px into view as
          // a sliver (8px in, it moves its width less 8px), or all of it in
          // over the canvas to where it would dock to peek. Reduced motion
          // moves it at once and fades it in. Short of a peek, it takes no
          // pointer: going, its controls' own transitions would carry its
          // visibility on a moment longer, unseen but still under it.
          stowed &&
            "transition-[translate,opacity,visibility] duration-200 ease-out motion-reduce:transition-[opacity,visibility]",
          stowed &&
            !peek.peeking && [
              "pointer-events-none",
              peek.sliver
                ? peek.side === "left"
                  ? "-translate-x-[calc(100%-8px)]"
                  : "translate-x-[calc(100%-8px)]"
                : [
                    "invisible opacity-0 motion-safe:opacity-100",
                    peek.side === "left"
                      ? "-translate-x-[calc(100%+1rem)]"
                      : "translate-x-[calc(100%+1rem)]",
                  ],
            ],
        )}
        style={
          docked
            ? {
                top: DOCKED_INSET_PX,
                bottom: DOCKED_INSET_PX,
                [stowed ? peek.side : home]: DOCKED_INSET_PX,
                width: layout.width,
              }
            : {
                // A shrinking window pulls a saved position into view.
                right: `clamp(0px, ${layout.right}px, calc(100% - ${layout.width}px))`,
                top: floatingTop,
                width: layout.width,
                // Its body scrolls within the window, under a whole header.
                maxHeight: `max(var(--leika-panel-header), calc(100% - ${floatingTop} - ${FLOATING_INSET_PX}px))`,
              }
        }
      >
        <div
          data-testid="control-panel-handle"
          className="flex h-(--leika-panel-header) cursor-grab touch-none items-center p-3 select-none active:cursor-grabbing"
          onPointerDown={onHeaderPointerDown}
        >
          <PanelHeader fold={fold} />
        </div>
        {/* Hidden rather than unmounted, so half-typed values survive a
            collapse. Its scroll edge starts 4px up in the header's empty
            padding, so what reaches past the first control's box, a focus
            ring or a slider's thumb, isn't cut. */}
        <div
          ref={holdContents}
          hidden={!hasGui || (layout.collapsed && !stowed)}
          className="-mt-1 min-h-0 scroll-py-2 overflow-x-hidden overflow-y-auto overscroll-contain rounded-[inherit] px-3 pt-1 pb-3"
          data-leika-panel-body
        />
        {(["left", "right"] as const)
          .filter((side) => side !== layout.placement && !stowed)
          .map((side) => (
            // Keyboard focus marks it in the ring color, as a pane divider. A
            // finger gets a wider strip.
            <div
              key={side}
              role="separator"
              tabIndex={0}
              aria-label="Resize controls"
              aria-orientation="vertical"
              aria-valuemin={MIN_CONTROL_WIDTH_PX}
              aria-valuemax={MAX_CONTROL_WIDTH_PX}
              aria-valuenow={layout.width}
              aria-keyshortcuts="ArrowLeft ArrowRight Shift+ArrowLeft Shift+ArrowRight"
              data-testid={`control-panel-resize-${side}`}
              className={cn(
                "group/resize absolute inset-y-0 z-10 flex w-2 cursor-ew-resize touch-none items-center justify-center outline-none pointer-coarse:w-6",
                side === "left"
                  ? "-left-1 pointer-coarse:-left-3"
                  : "-right-1 pointer-coarse:-right-3",
              )}
              onPointerDown={onResizePointerDown(side)}
              onKeyDown={onResizeKeyDown(side)}
            >
              <span
                aria-hidden="true"
                className="pointer-events-none h-8 max-h-full w-[3px] rounded-full bg-ring opacity-0 group-focus-visible/resize:opacity-100"
              />
            </div>
          ))}
      </aside>
    </>
  );
}

/** The keyboard's and a touch screen's way back to a panel collapsed into its
 * docked edge, where a mouse sees a sliver and peeks: a round button centered
 * on that edge, shown while it has keyboard focus, and always on a screen
 * without hover. */
function RevealButton({
  ref,
  edge,
  onClick,
}: {
  ref: React.Ref<HTMLButtonElement>;
  edge: Edge;
  onClick: () => void;
}) {
  const Icon = edge === "left" ? PanelLeftOpen : PanelRightOpen;
  return (
    <HeaderIconButton
      ref={ref}
      data-leika-panel-reveal={edge}
      aria-label="Expand controls"
      hint="Expand controls"
      onClick={onClick}
      className={cn(
        RAISED_CONTROL_CLASS,
        // Centered by its margins: the button's press nudge owns `translate`.
        "pointer-events-none absolute inset-y-0 z-10 my-auto opacity-0 transition-opacity duration-150 focus-visible:pointer-events-auto focus-visible:opacity-100 [@media(hover:none)]:pointer-events-auto [@media(hover:none)]:opacity-100",
        edge === "left" ? "left-2" : "right-2",
      )}
    >
      <Icon />
    </HeaderIconButton>
  );
}

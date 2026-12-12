import * as React from "react";

import { motionExceedsThreshold } from "@/dragUtils";
import { bindPointerGesture } from "@/pointerGesture";

/** Material's tooltips on a touch screen: a finger held this long on a
 * trigger opens its tooltip, which stays this long after the finger lifts,
 * unless a tap comes first. */
const LONG_PRESS_MS = 500;
const LINGER_MS = 1500;

/** A controlled tooltip that a long press on its trigger opens on a touch
 * screen, beside hover and keyboard focus, which open it as before. The press
 * neither selects text, calls up the system's menu, nor presses the trigger;
 * a finger that moves first, as a scroll's does, is no press. With
 * `onPress`, only a press opens the tooltip, and only where `onPress` says
 * there is something to show. Spread `root` on the `Tooltip` and `trigger`
 * on its `TooltipTrigger`. */
export function useLongPressTooltip(
  onPress?: (trigger: HTMLElement) => boolean,
) {
  const [open, setOpen] = React.useState(false);
  const timer = React.useRef<ReturnType<typeof setTimeout>>(undefined);
  // Abandons the press in progress.
  const press = React.useRef<(() => void) | null>(null);
  // A press held long enough, whose click is not the trigger's.
  const held = React.useRef(false);
  React.useEffect(
    () => () => {
      clearTimeout(timer.current);
      press.current?.();
    },
    [],
  );
  const root = {
    open,
    onOpenChange: (next: boolean) => {
      if (!next || onPress === undefined) setOpen(next);
    },
  };
  const trigger = {
    "data-leika-long-press": "",
    onPointerDown(event: React.PointerEvent<HTMLElement>) {
      held.current = false;
      press.current?.();
      if (event.pointerType !== "touch" || !event.isPrimary) return;
      const element = event.currentTarget;
      const start: [number, number] = [event.clientX, event.clientY];
      clearTimeout(timer.current);
      timer.current = setTimeout(() => {
        held.current = true;
        if (onPress?.(element) ?? true) setOpen(true);
      }, LONG_PRESS_MS);
      const end = (moved: boolean) => {
        detach();
        press.current = null;
        clearTimeout(timer.current);
        if (!held.current) return;
        const close = () => {
          held.current = false;
          setOpen(false);
        };
        // A press that turns into a drag, which clicks nothing, ends its
        // tooltip at once.
        if (moved) close();
        else timer.current = setTimeout(close, LINGER_MS);
      };
      const detach = bindPointerGesture(
        ({ clientX, clientY, pointerType }) => {
          if (motionExceedsThreshold(start, [clientX, clientY], pointerType))
            end(true);
        },
        () => end(false),
        event.pointerId,
      );
      press.current = () => end(true);
    },
    onContextMenu(event: React.MouseEvent) {
      if (press.current !== null || held.current) event.preventDefault();
    },
    onClickCapture(event: React.MouseEvent) {
      if (!held.current) return;
      held.current = false;
      event.preventDefault();
      event.stopPropagation();
    },
  };
  return { root, trigger };
}

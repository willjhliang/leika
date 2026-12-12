import * as React from "react";

import { SEGMENT_TRACK } from "@/components/ui/surface";
import { cn } from "@/lib/utils";

/** A row's setting for its item `index`: one value answers for every item,
 * or an array holds one per item. */
export function itemSetting<T extends string | boolean>(
  setting: T | T[],
  index: number,
): T {
  return Array.isArray(setting) ? setting[index] : setting;
}

/** The options split into runs of joined controls, as indices; the merge
 * flag of gap `i` joins option `i` to option `i + 1`. */
export function runsOf(
  options: string[],
  merge: boolean | boolean[],
): number[][] {
  const runs: number[][] = [];
  options.forEach((_, index) => {
    if (index > 0 && itemSetting(merge, index - 1))
      runs[runs.length - 1].push(index);
    else runs.push([index]);
  });
  return runs;
}

/** A run of buttons' box. It draws nothing: what a run looks like is the sum
 * of its controls, each keeping its own outline round its own corners, since
 * clipping rounded corners out of the controls would cut their outlines off.
 * `pt-px` sets the first line back down from its `-mt-px`. */
export const RUN_CLASS = "flex min-w-0 max-w-full flex-auto flex-wrap pt-px";

/** A button in a run: its label's width, stretched along its line and able
 * to shrink, pulled up a pixel to share the edge above it. A focused button
 * is raised over its neighbors, which would otherwise cover its ring. */
export const RUN_ITEM_CLASS =
  "-mt-px min-w-0 max-w-full flex-auto focus-visible:relative focus-visible:z-10";

/** A run of toggles: one segmented control, whose track wraps its segments
 * onto more lines as it must. Each segment takes its label's width,
 * stretched along its line and able to shrink, padded 6px a side so three
 * short options share a row in a panel of the default width. */
export const TOGGLE_RUN_CLASS = cn(
  "flex min-w-0 max-w-full flex-auto flex-wrap pointer-coarse:gap-y-1",
  SEGMENT_TRACK,
);
export const TOGGLE_ITEM_CLASS = "min-w-0 max-w-full flex-auto px-1.5";

/** Each control's corners and left edge in the run `run` of `count`
 * controls, as classes by index. The run reads as one rounded block, so a
 * control rounds the block's corners it holds, which on a wrapped run depends
 * on the lines it landed on: those are measured after layout and again
 * whenever the run resizes. */
export function useRunPlacement(
  run: React.RefObject<HTMLDivElement | null>,
  count: number,
): (index: number) => string {
  const [starts, setStarts] = React.useState([0]);
  React.useLayoutEffect(() => {
    const element = run.current!;
    const measure = () => {
      const next: number[] = [];
      let lineTop: number | null = null;
      element
        .querySelectorAll(":scope > :not([data-slot=separator])")
        .forEach((item, index) => {
          const top = Math.round(item.getBoundingClientRect().top);
          if (top !== lineTop) next.push(index);
          lineTop = top;
        });
      setStarts((current) => (current.join() === next.join() ? current : next));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [run, count]);
  const firstLineEnd = (starts[1] ?? count) - 1;
  const lastLineStart = starts[starts.length - 1];
  // Important, over each control's own rounding. Opening a line, a control
  // has no neighbor to its left to share an edge with.
  return (index) =>
    [
      index === 0 ? "rounded-tl-lg!" : "rounded-tl-none!",
      index === firstLineEnd ? "rounded-tr-lg!" : "rounded-tr-none!",
      index === lastLineStart ? "rounded-bl-lg!" : "rounded-bl-none!",
      index === count - 1 ? "rounded-br-lg!" : "rounded-br-none!",
      !starts.includes(index) && "-ml-px",
    ]
      .filter(Boolean)
      .join(" ");
}

/** A toggle in each colorway, on. Off, it sits flat in its track; on, it
 * is raised for "default", hairline and all, or filled with the accent for
 * "inverse", as a button of that colorway is. */
export const TOGGLE_CLASSES: Record<"default" | "inverse", string> = {
  default:
    "aria-pressed:bg-(--leika-raised) aria-pressed:text-foreground aria-pressed:shadow-(--leika-shadow-raised)",
  inverse:
    "aria-pressed:bg-primary aria-pressed:text-primary-foreground aria-pressed:hover:bg-primary/80",
};

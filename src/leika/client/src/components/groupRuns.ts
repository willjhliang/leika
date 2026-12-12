import * as React from "react";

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

/** A run's box. It draws nothing: what a run looks like is the sum of its
 * controls, each keeping its own outline round its own corners, since
 * clipping rounded corners out of the controls would cut their outlines off.
 * `pt-px` sets the first line back down from its `-mt-px`. */
export const RUN_CLASS = "flex min-w-0 max-w-full flex-auto flex-wrap pt-px";

/** A control in a run: its label's width, stretched along its line and able
 * to shrink, pulled up a pixel to share the edge above it. */
export const RUN_ITEM_CLASS = "-mt-px min-w-0 max-w-full flex-auto";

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
  // has no neighbour to its left to share an edge with.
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

/** A toggle in each colorway, off and on. Off, it is that colorway's button
 * at rest; on, it wears the fill that button takes under the pointer, without
 * the press's nudge. The pressed fills are important: in dark mode the
 * outlined role's resting tint ties with them on specificity and won on
 * order. */
export const TOGGLE_CLASSES: Record<"default" | "inverse", string> = {
  default: [
    "border border-border bg-(--leika-panel-surface) text-foreground",
    "hover:bg-muted hover:text-foreground",
    "aria-pressed:bg-muted! aria-pressed:text-foreground",
    "dark:border-input dark:bg-input/30 dark:hover:bg-input/50",
    "dark:aria-pressed:bg-input/50!",
  ].join(" "),
  inverse: [
    "border border-transparent bg-primary text-primary-foreground",
    "hover:bg-primary/80 hover:text-primary-foreground",
    "aria-pressed:bg-primary/80! aria-pressed:text-primary-foreground",
  ].join(" "),
};

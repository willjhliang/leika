/** Rex's segmented control, shared by button rows, toggle rows and tab groups:
 * a muted track whose raised segments wear `--segment-on`, the card in light
 * and a step above the track in dark, where the card sits below it. Each
 * segment rounds its own corners, so a wrapped track stays one block. */
export const SEGMENT_TRACK_CLASS =
  "flex min-w-0 max-w-full flex-auto flex-wrap gap-0.5 rounded-lg bg-muted p-0.5 [--segment-on:var(--card)] dark:[--segment-on:color-mix(in_oklch,var(--muted),var(--foreground)_12%)]";

/** A segment: its label's width, stretched along the line and able to shrink;
 * two steps shorter than a standalone button, so the track is that height. */
export const SEGMENT_CLASS =
  "h-7 min-w-0 max-w-full flex-auto rounded-md border-transparent shadow-none";

const TOGGLE_OFF =
  "bg-transparent text-muted-foreground hover:bg-transparent hover:text-foreground";

/** Toggles lie flat with their words a step back; on, a default one rises in
 * the track's raised fill and an inverse one fills with the accent. */
export const TOGGLE_SEGMENT_CLASSES: Record<"default" | "inverse", string> = {
  default: `${TOGGLE_OFF} aria-pressed:bg-(--segment-on) aria-pressed:text-foreground aria-pressed:shadow-(--leika-shadow-raised)`,
  inverse: `${TOGGLE_OFF} aria-pressed:bg-primary aria-pressed:text-primary-foreground aria-pressed:shadow-(--leika-shadow-raised) aria-pressed:hover:bg-primary/80 aria-pressed:hover:text-primary-foreground`,
};

/** A button is never on: a default one rests flat in the full foreground and
 * rises under the pointer; an inverse one keeps its accent fill. */
export const BUTTON_SEGMENT_CLASSES: Record<"default" | "inverse", string> = {
  default:
    "text-foreground hover:bg-(--segment-on) hover:shadow-(--leika-shadow-raised) dark:hover:bg-(--segment-on)",
  inverse: "",
};

/** The options split into runs of joined controls, as indices; `merge[i]`
 * joins option `i` to option `i + 1`. */
export function runsOf(options: string[], merge: boolean[]): number[][] {
  const runs: number[][] = [];
  options.forEach((_, index) => {
    if (index > 0 && merge[index - 1]) runs[runs.length - 1].push(index);
    else runs.push([index]);
  });
  return runs;
}

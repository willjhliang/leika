/** Rex's segmented control, shared by toggle rows, button rows and tab groups.
 *
 * A muted track holds the segments, and the segment that is on is raised off
 * it: white over the light track, and a step up from the dark one -- the dark
 * card sits BELOW the muted track rather than above it, so it would read as a
 * hole. The track names that raised fill once, as `--segment-on`, for
 * whichever state of a segment raises it.
 *
 * Each segment rounds all four of its own corners inside the track, which
 * carries the rounding of the whole. A track that wraps onto a second line is
 * still one rounded block, and no segment needs to know which line it landed
 * on.
 */
export const SEGMENT_TRACK_CLASS =
  "flex min-w-0 max-w-full flex-auto flex-wrap gap-0.5 rounded-lg bg-muted p-0.5 [--segment-on:var(--card)] dark:[--segment-on:color-mix(in_oklch,var(--muted),var(--foreground)_12%)]";

/** A segment's share of its track: its label's width to begin with, stretched
 * to fill the line, and able to shrink an oversized label inside one line.
 * Two steps shorter than a standalone button, so the track around it is that
 * button's height; a GUI row takes both down to its own 24px. */
export const SEGMENT_CLASS =
  "h-7 min-w-0 max-w-full flex-auto rounded-md border-transparent shadow-none";

/** A toggle in each colorway, off and on. Off, every toggle is flat on the
 * track with its words a step back. On, the default one is raised in the
 * track's raised fill, and the inverse one in the accent, the way the
 * inverse button is filled with it. */
export const TOGGLE_SEGMENT_CLASSES: Record<"default" | "inverse", string> = {
  default: [
    "bg-transparent text-muted-foreground hover:bg-transparent hover:text-foreground",
    "aria-pressed:bg-(--segment-on) aria-pressed:text-foreground aria-pressed:shadow-(--leika-shadow-raised)",
  ].join(" "),
  inverse: [
    "bg-transparent text-muted-foreground hover:bg-transparent hover:text-foreground",
    "aria-pressed:bg-primary aria-pressed:text-primary-foreground aria-pressed:shadow-(--leika-shadow-raised)",
    "aria-pressed:hover:bg-primary/80 aria-pressed:hover:text-primary-foreground",
  ].join(" "),
};

/** A button in each colorway. A button is never on, so a default one rests
 * flat on the track in the full foreground -- it is there to be pressed, not
 * a choice not taken -- and rises to the raised fill under the pointer. The
 * inverse one is filled with the accent throughout, as its standalone button
 * is. */
export const BUTTON_SEGMENT_CLASSES: Record<"default" | "inverse", string> = {
  default:
    "text-foreground hover:bg-(--segment-on) hover:shadow-(--leika-shadow-raised) dark:hover:bg-(--segment-on)",
  inverse: "",
};

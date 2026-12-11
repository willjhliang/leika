/** Smaller media is scaled up to this width, also the width before a size is
 * known. */
const FLOOR_PX = 880;
/** The popup's margin, padding and title bar. */
const CHROME_REM = 6;

export interface MediaSize {
  width: number;
  height: number;
}

/** The CSS width a media preview opens at: the media's own width, at least
 * the floor, capped by the window's width and, through the aspect ratio, its
 * height. Unknown sizes (audio, not yet decoded) open at the floor. */
export function mediaPreviewWidth(size: MediaSize | null): string {
  if (size === null) return `min(90vw, ${FLOOR_PX}px)`;
  const aspect = size.width / size.height;
  const wanted = Math.max(FLOOR_PX, size.width);
  return `min(90vw, calc((100dvh - ${CHROME_REM}rem) * ${aspect}), ${wanted}px)`;
}

/** Windowed, the popup is the media's shape and the media fills its width;
 * full-window, the media is contained. A branch rather than `in-data-[...]`
 * variants, which Tailwind wraps in `:where()` and so cannot win. */
export function previewMediaClassName(fullscreen: boolean): string {
  return fullscreen
    ? "block h-full w-full object-contain"
    : "mx-auto block h-auto w-full rounded-lg";
}

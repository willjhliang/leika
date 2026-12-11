// How a media preview is sized, shared by inline media expanded in place and
// previewed files.

/** Smaller media is scaled up to this width; also the width before a size is
 * known. */
const FLOOR_PX = 880;

/** The popup's margin, padding and title bar. */
const CHROME_REM = 6;

export interface MediaSize {
  width: number;
  height: number;
}

/** The CSS width a media preview opens at: the media's own width (at least
 * the floor), capped by the window's width and, through the aspect ratio, by
 * its height so a portrait never runs off the bottom. `null` (audio, or not
 * yet decoded) opens at the floor. */
export function mediaPreviewWidth(size: MediaSize | null): string {
  if (size === null) return `min(90vw, ${FLOOR_PX}px)`;
  const aspect = size.width / size.height;
  const wanted = Math.max(FLOOR_PX, size.width);
  return `min(90vw, calc((100dvh - ${CHROME_REM}rem) * ${aspect}), ${wanted}px)`;
}

/** Classes for a picture or video inside a preview. Windowed, the popup is
 * already the media's shape, so the media fills its width; full-window it is
 * the screen's shape, so the media is contained and letterboxed.
 *
 * A branch rather than `in-data-[...]` variants: Tailwind wraps those in
 * `:where()`, which ties them with the utilities they must beat. */
export function previewMediaClassName(fullscreen: boolean): string {
  return fullscreen
    ? "block h-full w-full object-contain"
    : "mx-auto block h-auto w-full rounded-lg";
}

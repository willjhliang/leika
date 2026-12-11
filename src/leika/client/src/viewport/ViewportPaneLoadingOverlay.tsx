import { Spinner } from "../components/ui/spinner";

/** Covers a pane's content on its own card surface while it loads, with a
 * muted spinner and the optional status text. */
export function ViewportPaneLoadingOverlay({
  loading,
}: {
  loading: true | string;
}) {
  const label =
    typeof loading === "string" && loading.length > 0 ? loading : "Loading";
  return (
    <div
      data-viewport-pane-loading
      role="status"
      aria-live="polite"
      aria-atomic="true"
      aria-label={label}
      className="absolute inset-0 z-10 flex items-center justify-center gap-2 bg-card p-4 text-center text-sm text-muted-foreground"
    >
      <Spinner aria-hidden="true" className="size-3.5" />
      {typeof loading === "string" ? <span>{loading}</span> : null}
    </div>
  );
}

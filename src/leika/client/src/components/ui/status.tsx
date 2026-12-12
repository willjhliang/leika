// Vendored from https://www.shadcn.io/components/status: its indicator dot,
// colored by its own `status`. See `src/leika/_licenses/shadcn-io-PROVENANCE.md`.

import { cn } from "@/lib/utils";

const DOT_COLORS = {
  online: "bg-emerald-500",
  offline: "bg-red-500",
  degraded: "bg-amber-500",
} as const;

export function StatusIndicator({
  status,
  className,
  ...props
}: React.ComponentProps<"span"> & { status: keyof typeof DOT_COLORS }) {
  const color = DOT_COLORS[status];
  return (
    <span className={cn("relative flex size-2", className)} {...props}>
      <span
        className={cn(
          "absolute inline-flex size-full animate-ping rounded-full opacity-75",
          color,
        )}
      />
      <span className={cn("relative inline-flex size-2 rounded-full", color)} />
    </span>
  );
}

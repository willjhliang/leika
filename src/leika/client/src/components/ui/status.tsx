// Vendored from https://www.shadcn.io/components/status, with shadcn's
// secondary Badge inlined. See `src/leika/_licenses/shadcn-io-PROVENANCE.md`.

import { useRender } from "@base-ui/react/use-render";

import { cn } from "@/lib/utils";

const DOT_COLORS =
  "group-[.online]:bg-emerald-500 group-[.offline]:bg-red-500 group-[.degraded]:bg-amber-500";

export function Status({
  className,
  status,
  variant = "secondary",
  render,
  ...props
}: useRender.ComponentProps<"span"> & {
  status: "online" | "offline" | "degraded";
  variant?: "secondary";
}) {
  return useRender({
    defaultTagName: "span",
    render,
    props: {
      className: cn(
        "group/badge h-5 w-fit shrink-0 justify-center overflow-hidden rounded-4xl border border-transparent px-2 py-0.5 text-xs font-medium whitespace-nowrap transition-all focus-visible:border-ring has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 aria-invalid:border-destructive [&>svg]:pointer-events-none [&>svg]:size-3! bg-secondary text-secondary-foreground [a]:hover:bg-secondary/80 flex items-center gap-2 group",
        status,
        className,
      ),
      ...props,
    },
    state: { slot: "badge", variant },
  });
}

export function StatusIndicator({
  className,
  ...props
}: React.ComponentProps<"span">) {
  return (
    <span className={cn("relative flex h-2 w-2", className)} {...props}>
      <span
        className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-75 ${DOT_COLORS}`}
      />
      <span
        className={`relative inline-flex h-2 w-2 rounded-full ${DOT_COLORS}`}
      />
    </span>
  );
}

export function StatusLabel({
  className,
  ...props
}: React.ComponentProps<"span">) {
  return <span className={cn("text-muted-foreground", className)} {...props} />;
}

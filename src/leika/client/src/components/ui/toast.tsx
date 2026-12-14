import { Toast as ToastPrimitive } from "@base-ui/react/toast";
import { Loader2Icon, XIcon } from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { FLOATING_SURFACE } from "@/components/ui/popup";

/** Per-toast options: the server can ask for a toast the user cannot dismiss. */
export type ToastData = { closeButton?: boolean };

export const toast = ToastPrimitive.createToastManager<ToastData>();

// Toasts sit at the bottom left, so they swipe away down or left. Under
// reduced motion a toast fades in and out in place and the stack snaps.
const TOAST_CLASS = cn(
  "group/toast pointer-events-auto absolute right-0 bottom-0 z-[calc(1000-var(--toast-index))] w-full origin-bottom bg-popover text-popover-foreground will-change-transform outline-none select-none focus-visible:focus-ring",
  FLOATING_SURFACE,
  "[--gap:0.75rem] [--height:var(--toast-frontmost-height,var(--toast-height))] [--offset-y:calc(var(--toast-offset-y)*-1+calc(var(--toast-index)*var(--gap)*-1)+var(--toast-swipe-movement-y))] [--peek:0.75rem] [--scale:calc(max(0,1-(var(--toast-index)*0.1)))] [--shrink:calc(1-var(--scale))]",
  "h-(--height) [transform:translateX(var(--toast-swipe-movement-x))_translateY(calc(var(--toast-swipe-movement-y)-(var(--toast-index)*var(--peek))-(var(--shrink)*var(--height))))_scale(var(--scale))] [transition:transform_500ms_var(--ease-out),opacity_500ms,height_150ms]",
  "motion-reduce:[transition:opacity_200ms,height_150ms] motion-reduce:data-starting-style:opacity-0 motion-reduce:data-ending-style:opacity-0",
  "after:absolute after:top-full after:left-0 after:h-[calc(var(--gap)+1px)] after:w-full after:content-['']",
  "data-expanded:h-(--toast-height) data-expanded:[transform:translateX(var(--toast-swipe-movement-x))_translateY(var(--offset-y))]",
  "data-limited:opacity-0 motion-safe:data-starting-style:[transform:translateY(150%)]",
  "motion-safe:[&[data-ending-style]:not([data-limited]):not([data-swipe-direction])]:[transform:translateY(150%)]",
  "motion-safe:data-ending-style:data-[swipe-direction=down]:[transform:translateY(calc(var(--toast-swipe-movement-y)+150%))]",
  "motion-safe:data-ending-style:data-[swipe-direction=left]:[transform:translateX(calc(var(--toast-swipe-movement-x)-150%))_translateY(var(--offset-y))]",
  "motion-safe:data-expanded:data-ending-style:data-[swipe-direction=down]:[transform:translateY(calc(var(--toast-swipe-movement-y)+150%))]",
  "motion-safe:data-expanded:data-ending-style:data-[swipe-direction=left]:[transform:translateX(calc(var(--toast-swipe-movement-x)-150%))_translateY(var(--offset-y))]",
);

function ToastList() {
  const { toasts } = ToastPrimitive.useToastManager<ToastData>();
  return toasts.map((item) => {
    const closeable = item.data?.closeButton !== false;
    return (
      <ToastPrimitive.Root
        key={item.id}
        toast={item}
        data-slot="toast"
        className={TOAST_CLASS}
        // A toast the server made undismissable offers no gesture either.
        swipeDirection={closeable ? ["down", "left"] : []}
        onKeyDown={(event) => {
          if (!closeable && event.key === "Escape")
            event.preventBaseUIHandler();
        }}
      >
        {/* The toast's height follows Base UI's measure of its content, so
            this box, not the content, takes that height to center and clip
            the content: content sized by the toast would resize as it is
            measured, a resize observer loop. */}
        <div className="flex h-full flex-col justify-center overflow-hidden">
          {/* The close button is out of flow, so the row is padded clear of its corner. */}
          <ToastPrimitive.Content
            data-slot="toast-content"
            className={cn(
              "flex items-center gap-3 p-4 transition-opacity duration-250 ease-out data-behind:opacity-0 data-expanded:opacity-100",
              closeable && "pr-10",
            )}
          >
            {/* The protocol's only toast type is "loading", shown as a spinner. */}
            {item.type === "loading" && (
              <span
                data-slot="toast-icon"
                className="shrink-0 [&_svg]:pointer-events-none [&_svg:not([class*='size-'])]:size-3.5"
              >
                <Loader2Icon className="animate-spin" aria-hidden="true" />
              </span>
            )}
            {/* Paths and ids wrap anywhere rather than run out of the toast. The
              description keeps its line breaks, such as a traceback's, and
              selects for copying, so a drag there is not a swipe. Each runs
              from its own text's start, as right-to-left text does. */}
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <ToastPrimitive.Title
                data-slot="toast-title"
                dir="auto"
                className="text-sm font-medium wrap-anywhere [text-wrap-style:balance]"
              />
              <ToastPrimitive.Description
                data-slot="toast-description"
                dir="auto"
                data-base-ui-swipe-ignore
                className="text-sm whitespace-pre-line text-muted-foreground wrap-anywhere select-text"
              />
            </div>
            {closeable && (
              // In the dialog close's corner; `after` widens the hit area.
              <ToastPrimitive.Close
                data-slot="toast-close"
                aria-label="Dismiss notification"
                render={<Button variant="ghost" size="icon-sm" />}
                className="absolute top-2 right-2 after:absolute after:-inset-2 after:content-['']"
              >
                <XIcon aria-hidden="true" />
              </ToastPrimitive.Close>
            )}
          </ToastPrimitive.Content>
        </div>
      </ToastPrimitive.Root>
    );
  });
}

export function Toaster({
  style,
  className,
  viewportRef,
  ...props
}: Omit<ToastPrimitive.Provider.Props, "toastManager"> & {
  /** Placement overrides for the viewport, which defaults to bottom-right. */
  style?: React.CSSProperties;
  className?: string;
  /** The viewport, for whatever carries it, as the phone sheet does. */
  viewportRef?: React.Ref<HTMLDivElement>;
}) {
  return (
    <ToastPrimitive.Provider toastManager={toast} {...props}>
      <ToastPrimitive.Portal data-slot="toast-portal">
        <ToastPrimitive.Viewport
          ref={viewportRef}
          data-slot="toast-viewport"
          style={style}
          className={cn(
            "pointer-events-none fixed inset-x-4 bottom-4 z-50 mx-auto w-auto max-w-sm outline-none sm:right-4 sm:left-auto sm:mx-0 sm:w-full",
            className,
          )}
        >
          <ToastList />
        </ToastPrimitive.Viewport>
      </ToastPrimitive.Portal>
    </ToastPrimitive.Provider>
  );
}

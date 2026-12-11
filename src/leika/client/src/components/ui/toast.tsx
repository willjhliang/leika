import { Toast as ToastPrimitive } from "@base-ui/react/toast";
import { Loader2Icon, XIcon } from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

/** Per-toast options: the server can ask for a toast the user cannot dismiss. */
export type ToastData = { closeButton?: boolean };

export const toast = ToastPrimitive.createToastManager<ToastData>();

const TOAST_CLASS = cn(
  "group/toast pointer-events-auto absolute right-0 bottom-0 z-[calc(1000-var(--toast-index))] w-full origin-bottom rounded-xl bg-popover text-popover-foreground shadow-(--leika-shadow-floating) will-change-transform outline-none select-none focus-visible:outline-2 focus-visible:outline-ring",
  "[--gap:0.75rem] [--height:var(--toast-frontmost-height,var(--toast-height))] [--offset-y:calc(var(--toast-offset-y)*-1+calc(var(--toast-index)*var(--gap)*-1)+var(--toast-swipe-movement-y))] [--peek:0.75rem] [--scale:calc(max(0,1-(var(--toast-index)*0.1)))] [--shrink:calc(1-var(--scale))]",
  "h-(--height) [transform:translateX(var(--toast-swipe-movement-x))_translateY(calc(var(--toast-swipe-movement-y)-(var(--toast-index)*var(--peek))-(var(--shrink)*var(--height))))_scale(var(--scale))] [transition:transform_500ms_cubic-bezier(0.22,1,0.36,1),opacity_500ms,height_150ms]",
  "after:absolute after:top-full after:left-0 after:h-[calc(var(--gap)+1px)] after:w-full after:content-['']",
  "data-expanded:h-(--toast-height) data-expanded:[transform:translateX(var(--toast-swipe-movement-x))_translateY(var(--offset-y))]",
  "data-limited:opacity-0 data-starting-style:[transform:translateY(150%)]",
  "[&[data-ending-style]:not([data-limited]):not([data-swipe-direction])]:[transform:translateY(150%)]",
  "data-ending-style:data-[swipe-direction=down]:[transform:translateY(calc(var(--toast-swipe-movement-y)+150%))]",
  "data-ending-style:data-[swipe-direction=left]:[transform:translateX(calc(var(--toast-swipe-movement-x)-150%))_translateY(var(--offset-y))]",
  "data-ending-style:data-[swipe-direction=right]:[transform:translateX(calc(var(--toast-swipe-movement-x)+150%))_translateY(var(--offset-y))]",
  "data-ending-style:data-[swipe-direction=up]:[transform:translateY(calc(var(--toast-swipe-movement-y)-150%))]",
  "data-expanded:data-ending-style:data-[swipe-direction=down]:[transform:translateY(calc(var(--toast-swipe-movement-y)+150%))]",
  "data-expanded:data-ending-style:data-[swipe-direction=left]:[transform:translateX(calc(var(--toast-swipe-movement-x)-150%))_translateY(var(--offset-y))]",
  "data-expanded:data-ending-style:data-[swipe-direction=right]:[transform:translateX(calc(var(--toast-swipe-movement-x)+150%))_translateY(var(--offset-y))]",
  "data-expanded:data-ending-style:data-[swipe-direction=up]:[transform:translateY(calc(var(--toast-swipe-movement-y)-150%))]",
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
      >
        {/* The close button is out of flow, so the row is padded clear of its corner. */}
        <ToastPrimitive.Content
          data-slot="toast-content"
          className={cn(
            "flex h-full items-center gap-3 overflow-hidden p-4 transition-opacity duration-250 ease-[cubic-bezier(0.22,1,0.36,1)] data-behind:opacity-0 data-expanded:opacity-100",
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
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <ToastPrimitive.Title
              data-slot="toast-title"
              className="text-sm font-medium"
            />
            <ToastPrimitive.Description
              data-slot="toast-description"
              className="text-sm text-muted-foreground"
            />
          </div>
          {closeable && (
            // In the dialog close's corner; `after` widens the hit area.
            <ToastPrimitive.Close
              data-slot="toast-close"
              aria-label="Close toast"
              render={<Button variant="ghost" size="icon-sm" />}
              className="absolute top-2 right-2 after:absolute after:-inset-2 after:content-['']"
            >
              <XIcon aria-hidden="true" />
            </ToastPrimitive.Close>
          )}
        </ToastPrimitive.Content>
      </ToastPrimitive.Root>
    );
  });
}

export function Toaster({
  style,
  ...props
}: Omit<ToastPrimitive.Provider.Props, "toastManager"> & {
  /** Placement overrides for the viewport, which defaults to bottom-right. */
  style?: React.CSSProperties;
}) {
  return (
    <ToastPrimitive.Provider toastManager={toast} {...props}>
      <ToastPrimitive.Portal data-slot="toast-portal">
        <ToastPrimitive.Viewport
          data-slot="toast-viewport"
          style={style}
          className="pointer-events-none fixed inset-x-4 bottom-4 z-50 mx-auto w-auto max-w-sm outline-none sm:right-4 sm:left-auto sm:mx-0 sm:w-full"
        >
          <ToastList />
        </ToastPrimitive.Viewport>
      </ToastPrimitive.Portal>
    </ToastPrimitive.Provider>
  );
}

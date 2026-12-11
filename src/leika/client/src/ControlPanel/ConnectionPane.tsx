import * as React from "react";

import { LEIKA_PROTOCOL } from "../WebsocketMessages";
import { useViewer } from "../ViewerContext";
import {
  QUALITY_LABELS,
  connectionStats,
  formatBytes,
  formatDuration,
  formatLatency,
  formatRate,
  useConnectionReading,
} from "../connectionStats";
import { HoverScrollText } from "../components/HoverScrollText";
import {
  guiLabelClassName,
  guiRowGridClassName,
} from "../components/guiLabelStyles";
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "../components/ui/popover";
import { Spinner } from "../components/ui/spinner";
import { Status, StatusIndicator, StatusLabel } from "../components/ui/status";
import { isViewportPageReady } from "../viewport/ViewportState";
import { cn } from "@/lib/utils";
import { POPOUT_WIDTH_CLASS } from "./controlWidth";

/** Each websocket state in the Status component's vocabulary. */
const CONNECTION_STATUS = {
  connected: { status: "online", text: "Connected" },
  reconnecting: { status: "degraded", text: "Connecting..." },
  inactive: { status: "offline", text: "Inactive" },
} as const;

/** One measurement, on the panel's own label column. */
function StatRow({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <div className={cn(guiRowGridClassName, "gap-2")} data-leika-connection-row>
      <HoverScrollText
        className={cn("text-sm", guiLabelClassName)}
        title={label}
      >
        {label}
      </HoverScrollText>
      <HoverScrollText className="gui-row-controls text-sm tabular-nums">
        {value}
        {detail !== undefined && (
          <span className="text-muted-foreground"> {detail}</span>
        )}
      </HoverScrollText>
    </div>
  );
}

/** What this browser measures of its link; the server only echoes pings. */
function ConnectionRows() {
  const { useGui, server } = useViewer();
  const connectionError = useGui((state) => state.connectionError);
  const websocketState = useGui((state) => state.websocketState);
  const reading = useConnectionReading();

  return (
    <div className="flex flex-col gap-2">
      {connectionError !== null && (
        <p className="text-xs text-destructive" role="alert">
          {connectionError}
        </p>
      )}
      <StatRow
        label="Quality"
        value={
          websocketState === "connected"
            ? QUALITY_LABELS[reading?.quality ?? "unknown"]
            : CONNECTION_STATUS[websocketState].text
        }
      />
      {/* The last round trip moves first when a link goes bad; the verdict
          is the median's. */}
      <StatRow
        label="Latency"
        value={formatLatency(reading?.latencyMs ?? null)}
        detail={
          reading?.medianLatencyMs != null
            ? `(median ${formatLatency(reading.medianLatencyMs)})`
            : undefined
        }
      />
      <StatRow
        label="Down"
        value={formatRate(reading?.downBytesPerSec ?? null)}
        detail={
          reading === null
            ? undefined
            : `(${formatBytes(reading.bytesReceived)} total)`
        }
      />
      <StatRow
        label="Up"
        value={formatRate(reading?.upBytesPerSec ?? null)}
        detail={
          reading === null
            ? undefined
            : `(${formatBytes(reading.bytesSent)} total)`
        }
      />
      <StatRow
        label="Messages"
        value={
          reading === null
            ? "--"
            : `${reading.messagesReceived} in, ${reading.messagesSent} out`
        }
      />
      <StatRow
        label="Connected"
        value={formatDuration(reading?.connectedForMs ?? null)}
        detail={
          reading !== null && reading.reconnects > 0
            ? `(${reading.reconnects} reconnect${reading.reconnects === 1 ? "" : "s"})`
            : undefined
        }
      />
      {reading !== null && reading.droppedSends > 0 && (
        <StatRow
          label="Dropped"
          value={`${reading.droppedSends} sent while down`}
        />
      )}
      {/* What a bug report needs, selectable to copy. */}
      <div className="pt-0.5 text-center text-xs break-all text-muted-foreground select-text">
        {server} (Protocol {LEIKA_PROTOCOL}).
      </div>
    </div>
  );
}

/** The connection badge, and the popout it opens. Measuring costs a ping a
 * second, so it runs only while the popout is open. */
export function ConnectionBadge() {
  const { useGui, useViewport } = useViewer();
  const websocketState = useGui((state) => state.websocketState);
  const pageReady = useViewport(isViewportPageReady);
  // A page replay borrows the badge only while the connection is healthy.
  const refreshing = websocketState === "connected" && !pageReady;
  const { status, text } = CONNECTION_STATUS[websocketState];
  const [open, setOpen] = React.useState(false);
  const badge = React.useRef<HTMLButtonElement>(null);

  React.useEffect(() => (open ? connectionStats.watch() : undefined), [open]);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        // The pill is the button itself, so its focus ring is its own.
        render={
          <Status
            status={status}
            variant="secondary"
            // A grey pill that darkens on hover and while open, like the icon
            // buttons beside it; the Badge base scopes hovers to anchors.
            className="gap-1.5 pr-2 pl-1 font-normal text-muted-foreground hover:bg-[color-mix(in_oklch,var(--secondary),var(--foreground)_6%)] hover:text-foreground aria-expanded:bg-[color-mix(in_oklch,var(--secondary),var(--foreground)_6%)] aria-expanded:text-foreground"
            render={
              <button
                ref={badge}
                type="button"
                // The header drags and folds the panel from `pointerdown`.
                onPointerDown={(event) => event.stopPropagation()}
                aria-label={`${refreshing ? "Loading page" : text}; connection details`}
                data-leika-connection-trigger
                data-leika-page-refreshing={refreshing ? "true" : undefined}
              />
            }
          />
        }
      >
        <span aria-hidden="true" className="flex shrink-0">
          {refreshing ? <Spinner className="size-3" /> : <StatusIndicator />}
        </span>
        <StatusLabel className="text-current" data-leika-connection-label>
          {refreshing ? "Loading" : text}
        </StatusLabel>
      </PopoverTrigger>
      {/* Live regions announce most reliably when already mounted. */}
      <span
        className="sr-only"
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {refreshing ? "Loading page" : ""}
      </span>
      <PopoverContent
        align="end"
        // Aligned to the header, whose end is the panel's edge.
        anchor={() =>
          badge.current?.closest("[data-leika-panel-header]") ?? badge.current
        }
        className={POPOUT_WIDTH_CLASS}
        data-leika-connection-popover
      >
        <PopoverHeader>
          <PopoverTitle>Connection</PopoverTitle>
          <PopoverDescription className="sr-only">
            What this browser is measuring on its link to the server.
          </PopoverDescription>
        </PopoverHeader>
        <ConnectionRows />
      </PopoverContent>
    </Popover>
  );
}

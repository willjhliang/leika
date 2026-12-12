// The panel header's popouts: the connection badge and its measurements, and
// the gear and this browser's display settings.

import { SettingsIcon } from "lucide-react";
import * as React from "react";

import { ColorRow } from "../components/ColorPicker";
import { cssColor, parseColor } from "../components/colorUtils";
import {
  guiLabelClassName,
  guiRowGridClassName,
} from "../components/guiLabelStyles";
import { HoverScrollText } from "../components/HoverScrollText";
import { Button } from "../components/ui/button";
import { Label } from "../components/ui/label";
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "../components/ui/popover";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
import { Spinner } from "../components/ui/spinner";
import { Status, StatusIndicator, StatusLabel } from "../components/ui/status";
import { Switch } from "../components/ui/switch";
import { useConnectionRows, connectionStats } from "../connectionStats";
import { cn } from "../lib/utils";
import { LEIKA_VERSION } from "../VersionInfo";
import { useViewer } from "../ViewerContext";
import { isViewportPageReady } from "../viewport/ViewportState";
import { LEIKA_PROTOCOL } from "../WebsocketMessages";
import { POPOUT_WIDTH_CLASS } from "./controlWidth";
import { HEADER_CONTROL_CLASS } from "./headerControl";

/** A popout off the panel header, aligned to the header's end (the panel's
 * edge) rather than to its trigger, which may resize under it. */
function HeaderPopout({
  name,
  title,
  description,
  trigger,
  open,
  onOpenChange,
  children,
}: {
  /** Names its `data-leika-<name>-popover` attribute. */
  name: string;
  title: string;
  /** For screen readers. */
  description: string;
  /** The trigger element, with its contents. */
  trigger: React.ReactElement;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children: React.ReactNode;
}) {
  const triggerRef = React.useRef<HTMLButtonElement>(null);
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger ref={triggerRef} render={trigger} />
      <PopoverContent
        align="end"
        anchor={() =>
          triggerRef.current?.closest("[data-leika-panel-header]") ??
          triggerRef.current
        }
        className={POPOUT_WIDTH_CLASS}
        {...{ [`data-leika-${name}-popover`]: "" }}
      >
        <PopoverHeader>
          <PopoverTitle>{title}</PopoverTitle>
          <PopoverDescription className="sr-only">
            {description}
          </PopoverDescription>
        </PopoverHeader>
        {children}
      </PopoverContent>
    </Popover>
  );
}

/** A labelled row on the generated GUI's label column. */
function PanelRow({
  label,
  htmlFor,
  children,
  ...props
}: React.ComponentProps<"div"> & { label: string; htmlFor?: string }) {
  return (
    <div className={cn(guiRowGridClassName, "gap-2")} {...props}>
      <Label
        htmlFor={htmlFor}
        className={cn("w-full min-w-0", guiLabelClassName)}
        title={label}
      >
        <HoverScrollText className="w-full">{label}</HoverScrollText>
      </Label>
      {children}
    </div>
  );
}

/** What a bug report needs, selectable to copy. */
function Footnote({ children }: { children: React.ReactNode }) {
  return (
    <div className="pt-0.5 text-center text-xs break-all text-muted-foreground select-text">
      {children}
    </div>
  );
}

/** Each websocket state in the Status component's vocabulary. */
const CONNECTION_STATUS = {
  connected: { status: "online", text: "Connected" },
  reconnecting: { status: "degraded", text: "Connecting..." },
  inactive: { status: "offline", text: "Inactive" },
} as const;

/** The connection badge, and the popout of what this browser measures of its
 * link. Measuring costs a ping a second, so it runs only while open. */
export function ConnectionBadge() {
  const { useGui, useViewport, server } = useViewer();
  const websocketState = useGui((state) => state.websocketState);
  const connectionError = useGui((state) => state.connectionError);
  // A page replay borrows the badge only while the connection is healthy.
  const refreshing =
    useViewport((state) => !isViewportPageReady(state)) &&
    websocketState === "connected";
  const { status, text } = CONNECTION_STATUS[websocketState];
  // Connected, the status is its dot, or a spinner while a page replays,
  // which leaves the header's room to the page menu and keeps it still; any
  // other state spells itself out.
  const quiet = websocketState === "connected";
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => (open ? connectionStats.watch() : undefined), [open]);
  const rows = useConnectionRows(websocketState === "connected" ? null : text);

  return (
    <>
      <HeaderPopout
        name="connection"
        title="Connection"
        description="What this browser is measuring on its link to the server."
        open={open}
        onOpenChange={setOpen}
        // The pill is the button itself, so its focus ring is its own. It
        // darkens on hover and while open, like the icon buttons beside it.
        trigger={
          <Status
            status={status}
            variant="secondary"
            className={cn(
              HEADER_CONTROL_CLASS,
              "gap-2 text-sm font-normal",
              quiet
                ? "w-(--leika-header-control) justify-center px-0"
                : "pr-3 pl-2.5",
            )}
            render={
              <button
                type="button"
                // The header drags and folds the panel from `pointerdown`.
                onPointerDown={(event) => event.stopPropagation()}
                aria-label={`${refreshing ? "Loading page" : text}; connection details`}
                title={quiet ? (refreshing ? "Loading page" : text) : undefined}
                data-leika-connection-trigger
                data-leika-page-refreshing={refreshing ? "true" : undefined}
              />
            }
          >
            <span aria-hidden="true" className="flex shrink-0">
              {refreshing ? (
                <Spinner className="size-3" />
              ) : (
                <StatusIndicator />
              )}
            </span>
            <StatusLabel
              hidden={quiet}
              className="text-current"
              data-leika-connection-label
            >
              {refreshing ? "Loading" : text}
            </StatusLabel>
          </Status>
        }
      >
        <div className="flex flex-col gap-2">
          {connectionError !== null && (
            <p className="text-xs text-destructive" role="alert">
              {connectionError}
            </p>
          )}
          {rows.map(({ label, value, detail }) => (
            <PanelRow key={label} label={label} data-leika-connection-row>
              <HoverScrollText className="gui-row-controls text-sm tabular-nums">
                {value}
                {detail !== undefined && (
                  <span className="text-muted-foreground"> {detail}</span>
                )}
              </HoverScrollText>
            </PanelRow>
          ))}
          <Footnote>
            {server} (Protocol {LEIKA_PROTOCOL}).
          </Footnote>
        </div>
      </HeaderPopout>
      {/* Live regions announce most reliably when already mounted. */}
      <span
        className="sr-only"
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {refreshing ? "Loading page" : ""}
      </span>
    </>
  );
}

const capitalized = (word: string) => word[0].toUpperCase() + word.slice(1);

function SelectRow<T extends string>({
  name,
  label,
  options,
  value,
  onChange,
}: {
  /** Names the trigger's `leika-settings-<name>` id. */
  name: string;
  label: string;
  options: readonly T[];
  value: T;
  onChange: (value: T) => void;
}) {
  const id = `leika-settings-${name}`;
  const items = options.map((option) => ({
    value: option,
    label: capitalized(option),
  }));
  return (
    <PanelRow label={label} htmlFor={id}>
      <div className="gui-row-controls flex min-w-0 items-center">
        <Select
          items={items}
          value={value}
          onValueChange={(next) => next !== null && onChange(next)}
        >
          <SelectTrigger id={id} className="w-full">
            <SelectValue className="min-w-0">
              <HoverScrollText>{capitalized(value)}</HoverScrollText>
            </SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              {items.map((item) => (
                <SelectItem key={item.value} value={item.value}>
                  {item.label}
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>
      </div>
    </PanelRow>
  );
}

/** Opens beside the workspace rather than navigating away from its session. */
function FooterLink({ href, children }: { href: string; children: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="underline underline-offset-2 hover:text-foreground"
    >
      {children}
    </a>
  );
}

/** The accent the picker opens on while none is chosen: the theme's own. */
const DEFAULT_ACCENT = "rgb(38, 38, 38)";

function SettingsRows() {
  const { useSettings } = useViewer();
  const settings = useSettings();
  const set = useSettings.set;
  const { darkMode, accentColor } = settings;
  return (
    <div className="flex flex-col gap-2" data-leika-settings-pane>
      <SelectRow
        name="theme"
        label="Theme"
        options={["auto", "light", "dark"]}
        value={darkMode === null ? "auto" : darkMode ? "dark" : "light"}
        onChange={(theme) =>
          set({ darkMode: theme === "auto" ? null : theme === "dark" })
        }
      />
      <PanelRow label="Pane titles" htmlFor="leika-settings-pane-titles">
        <Switch
          id="leika-settings-pane-titles"
          className="justify-self-start"
          checked={settings.showPaneTitles}
          onCheckedChange={(showPaneTitles) => set({ showPaneTitles })}
        />
      </PanelRow>
      <SelectRow
        name="pane-style"
        label="Pane style"
        options={["comfortable", "compact"]}
        value={settings.paneStyle}
        onChange={(paneStyle) => set({ paneStyle })}
      />
      <PanelRow label="Accent color" htmlFor="leika-settings-accent">
        <ColorRow
          id="leika-settings-accent"
          label="Accent color"
          alpha={false}
          value={parseColor(accentColor ?? DEFAULT_ACCENT)!}
          text={accentColor ?? "Default"}
          className="gui-row-controls"
          onReset={
            accentColor === null ? null : () => set({ accentColor: null })
          }
          onValueChange={(rgba) => set({ accentColor: cssColor(rgba, false) })}
        />
      </PanelRow>
      <SelectRow
        name="content-fit"
        label="Content fit"
        options={["fit", "fill", "stretch"]}
        value={settings.contentFit}
        onChange={(contentFit) => set({ contentFit })}
      />
      {/* The client's version is the server's: the server refuses any other. */}
      <Footnote>
        Leika v{LEIKA_VERSION}.{" "}
        <FooterLink href="https://github.com/willjhliang/leika">
          Source
        </FooterLink>
        ,{" "}
        <FooterLink href="https://willjhliang.github.io/leika/">
          docs
        </FooterLink>
        , and{" "}
        <FooterLink href="https://github.com/willjhliang/leika/tree/main/examples">
          examples
        </FooterLink>
        .
      </Footnote>
    </div>
  );
}

/** A round icon button in the panel header. */
export function HeaderIconButton({
  className,
  ...props
}: React.ComponentProps<typeof Button>) {
  return (
    <Button
      variant="ghost"
      className={cn(
        HEADER_CONTROL_CLASS,
        "size-(--leika-header-control) px-0 [&_svg:not([class*='size-'])]:size-[calc(var(--leika-header-control)*0.57)]",
        className,
      )}
      {...props}
    />
  );
}

/** The gear, and the popout of this browser's display preferences. */
export function SettingsButton() {
  const connected = useViewer().useGui(
    (state) => state.websocketState === "connected",
  );
  const [open, setOpen] = React.useState(false);
  // A popout left open behind the disabled gear would have nothing to close it.
  React.useEffect(() => {
    if (!connected) setOpen(false);
  }, [connected]);
  return (
    // The header drags and folds the panel from `pointerdown`. This wrapper
    // is the header's child that the idle panel's CSS fades.
    <span
      className="inline-flex"
      onPointerDown={(event) => event.stopPropagation()}
    >
      <HeaderPopout
        name="settings"
        title="Settings"
        description="Display preferences for this browser."
        open={open}
        onOpenChange={setOpen}
        trigger={
          <HeaderIconButton
            aria-label="Settings"
            disabled={!connected}
            data-leika-settings-trigger
          >
            <SettingsIcon />
          </HeaderIconButton>
        }
      >
        <SettingsRows />
      </HeaderPopout>
    </span>
  );
}

// The panel header's popouts: the connection status and its measurements,
// and the gear and this browser's display settings.

import { SettingsIcon } from "lucide-react";
import * as React from "react";

import { ColorRow } from "../components/ColorPicker";
import { cssColor, parseColor, type Rgba } from "../components/colorUtils";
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
import { StatusIndicator } from "../components/ui/status";
import { Switch } from "../components/ui/switch";
import { useConnectionRows, connectionStats } from "../connectionStats";
import { useColorScheme } from "../hooks/useColorScheme";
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

/** Each websocket state's dot and words. */
const CONNECTION_STATUS = {
  connected: { status: "online", text: "Connected" },
  reconnecting: { status: "degraded", text: "Connecting..." },
  inactive: { status: "offline", text: "Inactive" },
} as const;

/** The connection status, and the popout of what this browser measures of
 * its link. Measuring costs a ping a second, so it runs only while open. */
export function ConnectionStatus() {
  const { useGui, useViewport, server } = useViewer();
  const websocketState = useGui((state) => state.websocketState);
  const connectionError = useGui((state) => state.connectionError);
  // A page replay borrows the status only while the connection is healthy.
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
        trigger={
          <Button
            variant="ghost"
            className={cn(
              HEADER_CONTROL_CLASS,
              quiet
                ? "size-(--leika-header-control) px-0"
                : "gap-2 pr-3 pl-2.5 font-normal",
            )}
            // The header drags and folds the panel from `pointerdown`.
            onPointerDown={(event) => event.stopPropagation()}
            aria-label={`${refreshing ? "Loading page" : text}; connection details`}
            title={quiet ? (refreshing ? "Loading page" : text) : undefined}
            data-leika-connection-trigger
            data-leika-page-refreshing={refreshing ? "true" : undefined}
          >
            <span aria-hidden="true" className="flex shrink-0">
              {refreshing ? (
                <Spinner className="size-3" />
              ) : (
                <StatusIndicator status={status} />
              )}
            </span>
            <span hidden={quiet} data-leika-connection-label>
              {refreshing ? "Loading" : text}
            </span>
          </Button>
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

/** The theme's own accent in sRGB, from the document's `--primary` while no
 * chosen accent overrides it, so it follows the scheme. */
function themeAccent(): Rgba {
  const primary = getComputedStyle(document.documentElement)
    .getPropertyValue("--primary")
    .trim();
  // A canvas converts any CSS color, such as the theme's `oklch()`.
  const context = document
    .createElement("canvas")
    .getContext("2d", { willReadFrequently: true });
  if (context === null) return [0, 0, 0, 255];
  context.fillStyle = primary;
  context.fillRect(0, 0, 1, 1);
  const [red, green, blue] = context.getImageData(0, 0, 1, 1).data;
  return [red, green, blue, 255];
}

function SettingsRows() {
  const { useSettings } = useViewer();
  const settings = useSettings();
  const set = useSettings.set;
  const { darkMode, accentColor } = settings;
  // Read after the document's theme and accent are applied.
  const scheme = useColorScheme();
  const [stockAccent, setStockAccent] = React.useState(themeAccent);
  const stock = accentColor === null;
  React.useEffect(() => {
    if (stock) setStockAccent(themeAccent());
  }, [stock, scheme]);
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
          value={stock ? stockAccent : parseColor(accentColor)!}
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

/** The shell's round icon button: in the panel header, on a pane, and on
 * the edge a docked panel collapsed into. */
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

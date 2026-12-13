// The panel header's popouts: Leika's mark, which shows the connection and
// opens its measurements, and the gear and this browser's display settings.

import { SettingsIcon } from "lucide-react";
import * as React from "react";

import { ColorRow } from "../components/ColorPicker";
import { cssColor, parseColor, type Rgba } from "../components/colorUtils";
import { HintTooltip } from "../components/common";
import {
  guiLabelClassName,
  guiRowGridClassName,
  guiRowStackClassName,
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
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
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

/** A popout off the panel header, aligned to the header's edge on its
 * trigger's side (the panel's edge) rather than to the trigger itself, so it
 * grows from its corner on that edge, under the trigger. */
function HeaderPopout({
  name,
  align,
  title,
  description,
  hint,
  trigger,
  open,
  onOpenChange,
  children,
}: {
  /** Names its `data-leika-<name>-popover` attribute. */
  name: string;
  /** The header's edge its trigger sits at. */
  align: "start" | "end";
  title: string;
  /** For screen readers. */
  description: string;
  /** The trigger's tooltip, as a HeaderIconButton's `hint`. Given here, the
   * tooltip's trigger renders the popout's, so the two share one id, which
   * each finds its trigger by. */
  hint: string;
  /** The trigger element, with its contents. */
  trigger: React.ReactElement;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children: React.ReactNode;
}) {
  const triggerRef = React.useRef<HTMLButtonElement>(null);
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <HintTooltip hint={hint}>
        <PopoverTrigger ref={triggerRef} render={trigger} />
      </HintTooltip>
      <PopoverContent
        align={align}
        anchor={() =>
          triggerRef.current?.closest("[data-leika-panel-header]") ??
          triggerRef.current
        }
        className={cn(
          POPOUT_WIDTH_CLASS,
          align === "start"
            ? "data-[side=bottom]:origin-top-left data-[side=top]:origin-bottom-left"
            : "data-[side=bottom]:origin-top-right data-[side=top]:origin-bottom-right",
        )}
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

/** A labeled row on the generated GUI's label column, in a stack of rows
 * (`guiRowStackClassName`). */
function PanelRow({
  label,
  htmlFor,
  children,
  ...props
}: React.ComponentProps<"div"> & { label: string; htmlFor?: string }) {
  return (
    <div className={guiRowGridClassName} {...props}>
      <Label
        htmlFor={htmlFor}
        className={cn("w-full min-w-0", guiLabelClassName)}
      >
        <HoverScrollText className="w-full">{label}</HoverScrollText>
      </Label>
      {children}
    </div>
  );
}

/** What a bug report needs, selectable to copy, centered under the rows as
 * a credit line, 4px further from them than they are from each other. */
function Footnote({ children }: { children: React.ReactNode }) {
  return (
    <div className="pt-1 text-center text-xs break-all text-muted-foreground select-text">
      {children}
    </div>
  );
}

/** Each websocket state's words. */
const CONNECTION_STATUS = {
  connected: "Connected",
  reconnecting: "Connecting…",
  inactive: "Inactive",
} as const;

/** Whether the mark turns: from when `busy` starts, or `spin` asks for one
 * beat, until the end of the iteration it ends in, half a turn (after which
 * the bloom looks the same) or the pulse reduced motion draws instead, so it
 * stops without a jump. Spread the rest onto the turning element. */
function useTurn(busy: boolean) {
  const ref = React.useRef<HTMLImageElement>(null);
  const [turning, setTurning] = React.useState(busy);
  if (busy && !turning) setTurning(true);
  // A hidden mark runs no turn to finish.
  React.useEffect(() => {
    const running = ref.current
      ?.getAnimations()
      .some((animation) => animation instanceof CSSAnimation);
    if (!busy && !running) setTurning(false);
  }, [busy]);
  const onAnimationIteration = () => {
    if (!busy) setTurning(false);
  };
  const spin = () => setTurning(true);
  return [turning, { ref, onAnimationIteration }, spin] as const;
}

/** Leika's mark, the page's favicon so the bloom has one copy, shows the
 * connection: still while connected with the selected page ready, turning
 * while it connects or a page replays, and gray without a connection. A
 * click turns it once and opens the popout of what this browser measures of
 * its link, signed with Leika's version. Measuring costs a ping a second, so
 * it runs only while open. */
export function LeikaMark() {
  const { useGui, useViewport, server } = useViewer();
  const websocketState = useGui((state) => state.websocketState);
  const connectionError = useGui((state) => state.connectionError);
  // A page replay borrows the status only while the connection is healthy.
  const refreshing =
    useViewport((state) => !isViewportPageReady(state)) &&
    websocketState === "connected";
  const text = CONNECTION_STATUS[websocketState];
  // A refused connection, which no retry mends, names its reason.
  const status = refreshing ? "Loading page" : (connectionError ?? text);
  const [turning, turn, spin] = useTurn(
    refreshing || websocketState === "reconnecting",
  );
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => (open ? connectionStats.watch() : undefined), [open]);
  const rows = useConnectionRows(websocketState === "connected" ? null : text);
  const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');

  return (
    <>
      <HeaderPopout
        name="connection"
        align="start"
        title="Connection"
        description="What this browser is measuring on its link to the server."
        hint={status}
        open={open}
        onOpenChange={setOpen}
        trigger={
          <HeaderIconButton
            // A reason is a sentence; the name goes on past its period.
            aria-label={`${status.replace(/\.$/, "")}; connection details`}
            data-leika-connection-trigger
            onClick={spin}
          >
            {/* Reduced motion pulses rather than turns. */}
            <img
              src={icon?.href}
              alt=""
              draggable={false}
              {...turn}
              className={cn(
                // 4px inside its button at either header size, on the grid.
                "size-[calc(var(--leika-header-control)-0.5rem)] transition-[filter,opacity] duration-200",
                turning &&
                  "motion-safe:animate-mark-turn motion-reduce:animate-pulse",
                websocketState === "inactive" && "opacity-50 grayscale",
              )}
            />
          </HeaderIconButton>
        }
      >
        <div className={guiRowStackClassName}>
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
          {/* The client's version is the server's: the server refuses any
              other. */}
          <Footnote>
            <p data-leika-server-address>
              {server} (Protocol {LEIKA_PROTOCOL}).
            </p>
            <p data-leika-version>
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
            </p>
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
            {items.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.label}
              </SelectItem>
            ))}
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
    <div className={guiRowStackClassName} data-leika-settings-pane>
      <SelectRow
        name="theme"
        label="Theme"
        options={["auto", "light", "dark"]}
        value={darkMode === null ? "auto" : darkMode ? "dark" : "light"}
        onChange={(theme) =>
          set({ darkMode: theme === "auto" ? null : theme === "dark" })
        }
      />
      <SelectRow
        name="style"
        label="Style"
        options={["comfortable", "compact"]}
        value={settings.style}
        onChange={(style) => set({ style })}
      />
      <PanelRow label="Pane titles" htmlFor="leika-settings-pane-titles">
        <Switch
          id="leika-settings-pane-titles"
          className="justify-self-start"
          checked={settings.showPaneTitles}
          onCheckedChange={(showPaneTitles) => set({ showPaneTitles })}
        />
      </PanelRow>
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
    </div>
  );
}

/** The shell's round icon button: in the panel header, on a pane, and on
 * the edge a docked panel collapsed into. Its `hint` says what it does in the
 * shell's tooltip. It takes only the header controls' look, so a disclosure,
 * such as the phone sheet's fold, rests bare while expanded. */
export function HeaderIconButton({
  className,
  hint,
  ...props
}: React.ComponentProps<typeof Button> & { hint?: string }) {
  return (
    <HintTooltip hint={hint}>
      <Button
        variant={null}
        className={cn(
          HEADER_CONTROL_CLASS,
          "size-(--leika-header-control) corner-round px-0 [&_svg:not([class*='size-'])]:size-[calc(var(--leika-header-control)*0.57)]",
          className,
        )}
        {...props}
      />
    </HintTooltip>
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
    <HeaderPopout
      name="settings"
      align="end"
      title="Settings"
      description="Display preferences for this browser."
      hint="Settings"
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
  );
}

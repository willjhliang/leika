import { SettingsIcon } from "lucide-react";
import * as React from "react";

import type { ImageFit, PaneStyle } from "../ClientSettings";
import { LEIKA_VERSION } from "../VersionInfo";
import { useViewer } from "../ViewerContext";
import { ColorRow } from "../components/ColorPicker";
import { cssColor, parseColor } from "../components/colorUtils";
import { HoverScrollText } from "../components/HoverScrollText";
import {
  guiLabelClassName,
  guiRowGridClassName,
} from "../components/guiLabelStyles";
import { Button } from "../components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "../components/ui/popover";
import { Label } from "../components/ui/label";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
import { Switch } from "../components/ui/switch";
import { cn } from "@/lib/utils";
import { POPOUT_WIDTH_CLASS } from "./controlWidth";

/** The accent the picker opens on while none is chosen: the theme's own. */
const DEFAULT_ACCENT = "rgb(38, 38, 38)";

type Theme = "auto" | "light" | "dark";

const THEME_ITEMS: { value: Theme; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

const PANE_STYLE_ITEMS: { value: PaneStyle; label: string }[] = [
  { value: "comfortable", label: "Comfortable" },
  { value: "compact", label: "Compact" },
];

const IMAGE_FIT_ITEMS: { value: ImageFit; label: string }[] = [
  { value: "fit", label: "Fit" },
  { value: "fill", label: "Fill" },
  { value: "stretch", label: "Stretch" },
];

/** A labelled row on the generated GUI's label column. Not `GuiInputRow`,
 * which marks itself as a row of the server's GUI. */
function SettingsRow({
  htmlFor,
  label,
  children,
}: {
  htmlFor: string;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className={cn(guiRowGridClassName, "gap-2")}>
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

function SettingsSelectRow<T extends string>({
  id,
  label,
  items,
  value,
  onValueChange,
}: {
  id: string;
  label: string;
  items: { value: T; label: string }[];
  value: T;
  onValueChange: (value: T) => void;
}) {
  return (
    <SettingsRow htmlFor={id} label={label}>
      <div className="gui-row-controls flex min-w-0 items-center">
        <Select
          items={items}
          value={value}
          onValueChange={(next) => next !== null && onValueChange(next)}
        >
          <SelectTrigger id={id} className="w-full">
            <SelectValue className="min-w-0">
              <HoverScrollText>
                {items.find((item) => item.value === value)?.label ?? value}
              </HoverScrollText>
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
    </SettingsRow>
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

function SettingsRows() {
  const { useSettings } = useViewer();
  const settings = useSettings();
  const set = useSettings.set;
  const { darkMode, accentColor } = settings;

  return (
    <div className="flex flex-col gap-2" data-leika-settings-pane>
      <SettingsSelectRow
        id="leika-settings-theme"
        label="Theme"
        items={THEME_ITEMS}
        value={darkMode === null ? "auto" : darkMode ? "dark" : "light"}
        onValueChange={(theme) =>
          set({ darkMode: theme === "auto" ? null : theme === "dark" })
        }
      />
      <SettingsRow htmlFor="leika-settings-pane-titles" label="Pane titles">
        <Switch
          id="leika-settings-pane-titles"
          className="justify-self-start"
          checked={settings.showPaneTitles}
          onCheckedChange={(showPaneTitles) => set({ showPaneTitles })}
        />
      </SettingsRow>
      <SettingsSelectRow
        id="leika-settings-pane-style"
        label="Pane style"
        items={PANE_STYLE_ITEMS}
        value={settings.paneStyle}
        onValueChange={(paneStyle) => set({ paneStyle })}
      />
      <SettingsRow htmlFor="leika-settings-accent" label="Accent color">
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
      </SettingsRow>
      <SettingsSelectRow
        id="leika-settings-image-fit"
        label="Image fit"
        items={IMAGE_FIT_ITEMS}
        value={settings.imageFit}
        onValueChange={(imageFit) => set({ imageFit })}
      />
      {/* What a bug report needs, selectable to copy. The client's version
          is the server's: the server refuses any other. */}
      <div className="pt-0.5 text-center text-xs text-muted-foreground select-text">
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
      </div>
    </div>
  );
}

/** The gear, and the popout of this browser's display preferences. */
export function SettingsButton() {
  const { useGui } = useViewer();
  const connected = useGui((state) => state.websocketState === "connected");
  const [opened, setOpened] = React.useState(false);
  const gear = React.useRef<HTMLSpanElement>(null);

  // A popout left open behind the disabled gear would have nothing to close it.
  React.useEffect(() => {
    if (!connected) setOpened(false);
  }, [connected]);

  return (
    // The header drags and folds the panel from `pointerdown`.
    <span
      ref={gear}
      className="inline-flex"
      onPointerDown={(event) => event.stopPropagation()}
    >
      <Popover open={opened} onOpenChange={setOpened}>
        <PopoverTrigger
          render={
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="Settings"
              disabled={!connected}
              data-leika-settings-trigger
            />
          }
        >
          <SettingsIcon className="size-3.5" />
        </PopoverTrigger>
        <PopoverContent
          id="leika-settings"
          align="end"
          // Aligned to the header, whose end is the panel's edge, like every
          // other popout in the panel.
          anchor={() =>
            gear.current?.closest("[data-leika-panel-header]") ?? gear.current
          }
          className={POPOUT_WIDTH_CLASS}
          data-leika-settings-popover
        >
          <PopoverHeader>
            <PopoverTitle>Settings</PopoverTitle>
            <PopoverDescription className="sr-only">
              Display preferences for this browser.
            </PopoverDescription>
          </PopoverHeader>
          <SettingsRows />
        </PopoverContent>
      </Popover>
    </span>
  );
}

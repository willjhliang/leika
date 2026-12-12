import { SearchIcon, CheckIcon } from "lucide-react";
import * as React from "react";
import { Command as CommandPrimitive } from "cmdk";

import { cn, slotted } from "@/lib/utils";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { InputGroup } from "@/components/ui/input-group";

export const Command = slotted(
  CommandPrimitive,
  "command",
  "flex size-full flex-col overflow-hidden bg-popover p-1 text-popover-foreground",
);

export function CommandDialog({
  title,
  description,
  children,
  ...props
}: Omit<React.ComponentProps<typeof Dialog>, "children"> & {
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <Dialog {...props}>
      {/* The keyboard opens it, so it answers at once; its sr-only header
          lives inside, absent while it is closed. */}
      <DialogContent
        className="top-1/3 translate-y-0 overflow-hidden p-0"
        showCloseButton={false}
        animated={false}
      >
        <DialogHeader className="sr-only">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {children}
      </DialogContent>
    </Dialog>
  );
}

export function CommandInput({
  className,
  ...props
}: React.ComponentProps<typeof CommandPrimitive.Input>) {
  return (
    <div data-slot="command-input-wrapper" className="p-1 pb-0">
      <InputGroup className="h-8! rounded-[calc(var(--leika-panel-radius)-var(--spacing)*2)] border-transparent bg-(--leika-well) hover:border-transparent *:data-[slot=input-group-addon]:pl-2!">
        <CommandPrimitive.Input
          data-slot="command-input"
          // 16px on touch screens, where a smaller field zooms the page.
          className={cn(
            "w-full text-sm outline-hidden disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:text-base",
            className,
          )}
          {...props}
        />
        <div
          role="group"
          data-slot="input-group-addon"
          data-align="inline-start"
          className="order-first flex h-auto cursor-text items-center justify-center gap-2 py-1.5 pl-2 text-sm font-medium text-muted-foreground select-none group-data-[disabled=true]/input-group:opacity-50 [&>svg:not([class*='size-'])]:size-3.5"
          onClick={(event) =>
            event.currentTarget.parentElement?.querySelector("input")?.focus()
          }
        >
          <SearchIcon className="size-3.5 shrink-0 opacity-50" />
        </div>
      </InputGroup>
    </div>
  );
}

export const CommandList = slotted(
  CommandPrimitive.List,
  "command-list",
  "no-scrollbar max-h-72 scroll-py-1 overflow-x-hidden overflow-y-auto outline-none",
);

export const CommandEmpty = slotted(
  CommandPrimitive.Empty,
  "command-empty",
  "py-6 text-center text-sm",
);

export const CommandGroup = slotted(
  CommandPrimitive.Group,
  "command-group",
  "overflow-hidden p-1 text-foreground **:[[cmdk-group-heading]]:px-2 **:[[cmdk-group-heading]]:py-1.5 **:[[cmdk-group-heading]]:text-xs **:[[cmdk-group-heading]]:font-medium **:[[cmdk-group-heading]]:text-muted-foreground",
);

export function CommandItem({
  className,
  children,
  ...props
}: React.ComponentProps<typeof CommandPrimitive.Item>) {
  return (
    <CommandPrimitive.Item
      data-slot="command-item"
      className={cn(
        "group/command-item relative flex cursor-default items-center gap-2 rounded-[calc(var(--leika-panel-radius)-var(--spacing)*2)] px-2 py-1.5 text-sm outline-hidden select-none data-[disabled=true]:pointer-events-none data-[disabled=true]:opacity-50 data-selected:bg-muted data-selected:text-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5 data-selected:*:[svg]:text-foreground",
        className,
      )}
      {...props}
    >
      {children}
      <CheckIcon className="ml-auto opacity-0 group-has-data-[slot=command-shortcut]/command-item:hidden group-data-[checked=true]/command-item:opacity-100" />
    </CommandPrimitive.Item>
  );
}

export const CommandShortcut = slotted(
  "span",
  "command-shortcut",
  "ml-auto text-xs tracking-widest text-muted-foreground group-data-selected/command-item:text-foreground",
);

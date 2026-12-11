import * as React from "react";

import type { Message } from "../WebsocketMessages";

interface GuiComponentContext {
  setValue: (id: string, value: NonNullable<unknown>) => void;
  /** Throttled, and coalescing per control: pass `coalesce: false` for a
   * message that reports something that happened, such as a press, rather
   * than what a control now reads. */
  messageSender: (message: Message, options?: { coalesce?: boolean }) => void;
  GuiContainer: React.FC<{ containerUuid: string; unwrapped?: boolean }>;
}

export const GuiComponentContext =
  React.createContext<GuiComponentContext | null>(null);

export function useGuiComponent(): GuiComponentContext {
  const context = React.useContext(GuiComponentContext);
  if (context === null)
    throw new Error("useGuiComponent must be used within a generated GUI");
  return context;
}

import * as React from "react";

import { useViewer } from "./ViewerContext";
import GeneratedGuiContainer from "./ControlPanel/Generated";
import type { GuiModal } from "./ControlPanel/GuiState";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "./components/ui/dialog";
import { shallowArrayEqual } from "./utils/shallowArrayEqual";

export function LeikaModal() {
  const viewer = useViewer();

  const modals = viewer.useGui((state) => state.modals, shallowArrayEqual);
  return modals.map((conf) => <GeneratedModal key={conf.uuid} conf={conf} />);
}

function GeneratedModal({ conf }: { conf: GuiModal }) {
  const viewer = useViewer();
  const popupRef = React.useRef<HTMLDivElement>(null);
  // A reconnect's retained GUI is inert, as in the panel: an edit or a
  // dismissal there would reach no Python.
  const retained = viewer.useGui((state) => state.replay === "retained");
  // Opened once mounted, so Base UI plays its entrance. A dismissal here or
  // Python's removal closes it, and it goes once its exit has played, its
  // controls in it all the while.
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const shown = mounted && !conf.closing;
  // Base UI ends only an exit it has begun: one Python closed before it
  // opened goes at once.
  const opened = React.useRef(false);
  React.useEffect(() => {
    if (shown) opened.current = true;
    else if (conf.closing && !opened.current)
      viewer.guiActions.dropModal(conf.uuid);
  });
  return (
    <Dialog
      open={shown}
      onOpenChange={(next) => {
        if (next || retained) return;
        viewer.guiActions.dismissModal(conf.uuid);
        viewer.mutable.current.sendMessage({
          type: "GuiCloseModalMessage",
          uuid: conf.uuid,
        });
      }}
      onOpenChangeComplete={(next) => {
        if (!next) viewer.guiActions.dropModal(conf.uuid);
      }}
    >
      {/* No z-index of its own: dialogs and their nested portals stack by
          portal order, and raising this popup would strand its backdrop and
          popups under it. The title stays while the controls scroll. */}
      <DialogContent
        ref={popupRef}
        inert={retained}
        // The server, not a tap, opens it: on a touch screen focusing its
        // first field would raise the keyboard over it.
        initialFocus={() =>
          matchMedia("(pointer: coarse)").matches ? popupRef.current : true
        }
        className="flex max-h-[calc(100dvh-2rem)] flex-col overflow-hidden sm:max-w-lg"
      >
        {/* Clear of the close button in the corner. */}
        <DialogHeader className="pe-6">
          <DialogTitle>{conf.title}</DialogTitle>
        </DialogHeader>
        {/* Tabular figures, as in the panel. */}
        <div className="-mx-4 -mb-4 min-h-0 scroll-py-1.5 overflow-y-auto overscroll-contain px-4 pb-4 tabular-nums">
          <GeneratedGuiContainer containerUuid={conf.uuid} />
        </div>
      </DialogContent>
    </Dialog>
  );
}

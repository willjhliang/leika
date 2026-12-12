import * as React from "react";

import { useViewer } from "./ViewerContext";
import { GuiModalMessage } from "./WebsocketMessages";
import GeneratedGuiContainer from "./ControlPanel/Generated";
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

function GeneratedModal({ conf }: { conf: GuiModalMessage }) {
  const viewer = useViewer();
  const popupRef = React.useRef<HTMLDivElement>(null);
  // Opened once mounted, so Base UI plays its entrance. A dismissal closes it
  // here at once; the server hears once the exit has played, since its
  // removal takes the modal's controls with it.
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => setOpen(true), []);
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) setOpen(false);
      }}
      onOpenChangeComplete={(next) => {
        if (next) return;
        viewer.mutable.current.sendMessage({
          type: "GuiCloseModalMessage",
          uuid: conf.uuid,
        });
      }}
    >
      {/* No z-index of its own: dialogs and their nested portals stack by
          portal order, and raising this popup would strand its backdrop and
          popups under it. The title stays while the controls scroll. */}
      <DialogContent
        ref={popupRef}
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
        <div className="-mx-4 -mb-4 min-h-0 overflow-y-auto overscroll-contain px-4 pb-4">
          <GeneratedGuiContainer containerUuid={conf.uuid} />
        </div>
      </DialogContent>
    </Dialog>
  );
}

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
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (open) return;
        // Dismissing asks the server to close the modal; its echo removes the
        // modal and its components from every client.
        viewer.mutable.current.sendMessage({
          type: "GuiCloseModalMessage",
          uuid: conf.uuid,
          removed_uuids: [],
        });
      }}
    >
      {/* No z-index of its own: dialogs and their nested portals stack by
          portal order, and raising this popup would strand its backdrop and
          popups under it. */}
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="text-sm">{conf.title}</DialogTitle>
        </DialogHeader>
        <GeneratedGuiContainer containerUuid={conf.uuid} />
      </DialogContent>
    </Dialog>
  );
}

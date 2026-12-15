import * as React from "react";

import ButtonComponent from "../components/Button";
import ButtonGroupComponent, {
  ToggleGroupComponent,
} from "../components/ButtonGroup";
import ColorComponent from "../components/Color";
import DropdownComponent from "../components/Dropdown";
import FolderComponent, { FormComponent } from "../components/Folder";
import { guiRowStackClassName } from "../components/guiLabelStyles";
import ListComponent from "../components/List";
import { ImageComponent, PlotlyComponent } from "../components/Media";
import {
  PlaybackComponent,
  VideoControlsComponent,
} from "../components/Playback";
import {
  CheckboxComponent,
  DividerComponent,
  HtmlComponent,
  NumberInputComponent,
  ProgressBarComponent,
  VectorComponent,
} from "../components/SimpleControls";
import SliderComponent from "../components/Slider";
import TextInputComponent from "../components/TextInput";
import UploadButtonComponent from "../components/UploadButton";
import { useViewer } from "../ViewerContext";
import type { GuiComponentMessage } from "../WebsocketMessages";
import { useThrottledMessageSender } from "../WebsocketUtils";
import { GuiComponentContext } from "./GuiComponentContext";

/** The component that draws each type of GUI element. */
const COMPONENTS: {
  [T in GuiComponentMessage["type"]]: React.ComponentType<
    Extract<GuiComponentMessage, { type: T }>
  >;
} = {
  GuiButtonGroupMessage: ButtonGroupComponent,
  GuiButtonMessage: ButtonComponent,
  GuiCheckboxMessage: CheckboxComponent,
  GuiColorMessage: ColorComponent,
  GuiDividerMessage: DividerComponent,
  GuiDropdownMessage: DropdownComponent,
  GuiFolderMessage: FolderComponent,
  GuiFormMessage: FormComponent,
  GuiHtmlMessage: HtmlComponent,
  GuiImageMessage: ImageComponent,
  GuiListMessage: ListComponent,
  GuiMultiSliderMessage: SliderComponent,
  GuiNumberMessage: NumberInputComponent,
  GuiPlaybackMessage: PlaybackComponent,
  GuiPlotlyMessage: PlotlyComponent,
  GuiProgressBarMessage: ProgressBarComponent,
  GuiSliderMessage: SliderComponent,
  GuiTextMessage: TextInputComponent,
  GuiToggleGroupMessage: ToggleGroupComponent,
  GuiUploadButtonMessage: UploadButtonComponent,
  GuiVectorMessage: VectorComponent,
  GuiVideoControlsMessage: VideoControlsComponent,
};

const NO_CHILDREN: string[] = [];

/** A generated GUI: one container, and the services its controls share. */
export default React.memo(function GeneratedGuiContainer({
  containerUuid,
}: {
  containerUuid: string;
}) {
  const edit = useViewer().guiActions.edit;
  const messageSender = useThrottledMessageSender().send;
  const context = React.useMemo(
    () => ({
      GuiContainer,
      messageSender,
      setValue: (uuid: string, value: NonNullable<unknown>) =>
        messageSender(edit(uuid, value)),
    }),
    [edit, messageSender],
  );
  return (
    <GuiComponentContext value={context}>
      <GuiContainer containerUuid={containerUuid} />
    </GuiComponentContext>
  );
});

const GuiContainer = React.memo(function GuiContainer({
  containerUuid,
  unwrapped = false,
}: {
  containerUuid: string;
  /** Render the children straight into the nearest GUI stack. */
  unwrapped?: boolean;
}) {
  const children = useViewer()
    .useGui(
      (state) => state.childrenFromContainerUuid[containerUuid] ?? NO_CHILDREN,
    )
    .map((uuid) => <GeneratedInput key={uuid} guiUuid={uuid} />);
  if (unwrapped) return <>{children}</>;
  return (
    <div className={guiRowStackClassName} data-leika-gui-container>
      {children}
    </div>
  );
});

/** One GUI element, subscribed to its own config so that its updates render
 * only it. Hiding keeps it mounted, out of layout, focus and the
 * accessibility tree, so showing it again loads nothing and keeps what was
 * typed; the wrapper otherwise leaves the layout to the element. */
const GeneratedInput = React.memo(function GeneratedInput({
  guiUuid,
}: {
  guiUuid: string;
}) {
  const config = useViewer().useGuiConfig(guiUuid);
  if (config === undefined) return null;
  const Component = COMPONENTS[config.type] as React.ComponentType<
    typeof config
  >;
  return (
    <div className="contents" hidden={!config.props.visible}>
      <Component {...config} />
    </div>
  );
});

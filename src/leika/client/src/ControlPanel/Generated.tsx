import * as React from "react";

import ButtonComponent from "../components/Button";
import ButtonGroupComponent from "../components/ButtonGroup";
import CheckboxComponent from "../components/Checkbox";
import ColorComponent from "../components/Color";
import DividerComponent from "../components/Divider";
import DropdownComponent from "../components/Dropdown";
import FolderComponent from "../components/Folder";
import FormComponent from "../components/Form";
import HtmlComponent from "../components/Html";
import ImageComponent from "../components/Image";
import ListComponent from "../components/List";
import MultiSliderComponent from "../components/MultiSlider";
import NumberInputComponent from "../components/NumberInput";
import PlaybackComponent from "../components/Playback";
import PlotlyComponent from "../components/PlotlyComponent";
import ProgressBarComponent from "../components/ProgressBar";
import SliderComponent from "../components/Slider";
import TabGroupComponent from "../components/TabGroup";
import TextInputComponent from "../components/TextInput";
import ToggleGroupComponent from "../components/ToggleGroup";
import UploadButtonComponent from "../components/UploadButton";
import VectorComponent from "../components/Vector";
import VideoControlsComponent from "../components/VideoControls";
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
  GuiMultiSliderMessage: MultiSliderComponent,
  GuiNumberMessage: NumberInputComponent,
  GuiPlaybackMessage: PlaybackComponent,
  GuiPlotlyMessage: PlotlyComponent,
  GuiProgressBarMessage: ProgressBarComponent,
  GuiSliderMessage: SliderComponent,
  GuiTabGroupMessage: TabGroupComponent,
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
  const updateGuiProps = useViewer().guiActions.updateGuiProps;
  const messageSender = useThrottledMessageSender().send;
  const context = React.useMemo(
    () => ({
      GuiContainer,
      messageSender,
      setValue: (uuid: string, value: NonNullable<unknown>) => {
        updateGuiProps(uuid, { value });
        messageSender({ type: "GuiUpdateMessage", uuid, updates: { value } });
      },
    }),
    [updateGuiProps, messageSender],
  );
  return (
    <GuiComponentContext.Provider value={context}>
      <GuiContainer containerUuid={containerUuid} />
    </GuiComponentContext.Provider>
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
    <div
      className="flex w-full min-w-0 flex-col gap-2"
      data-leika-gui-container
    >
      {children}
    </div>
  );
});

/** One GUI element, subscribed to its own config so that its updates render
 * only it. Hiding unmounts: an element that comes back is rebuilt from the
 * server's props, with no stale local state. */
const GeneratedInput = React.memo(function GeneratedInput({
  guiUuid,
}: {
  guiUuid: string;
}) {
  const config = useViewer().useGuiConfig(guiUuid);
  if (config === undefined || !config.props.visible) return null;
  const Component = COMPONENTS[config.type] as React.ComponentType<
    typeof config
  >;
  return <Component {...config} />;
});

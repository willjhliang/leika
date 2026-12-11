import React from "react";

import { GuiPlotlyMessage } from "../WebsocketMessages";
import { PlotlyPlot } from "../viewport/PlotlyPlot";
import { MediaPreview, MediaSurface } from "./MediaPreview";

export default function PlotlyComponent({
  uuid,
  props: {
    _plotly_json_str: plotlyJsonString,
    _theme_templates: themeTemplates,
    aspect,
  },
}: GuiPlotlyMessage) {
  const [opened, setOpened] = React.useState(false);
  const plot = (
    <PlotlyPlot
      figureJson={plotlyJsonString}
      themeTemplates={themeTemplates}
      aspect={aspect}
      className="overflow-hidden"
    />
  );
  return (
    <>
      <MediaSurface subject="plot" onExpand={() => setOpened(true)}>
        {plot}
      </MediaSurface>
      {/* The protocol gives a plot no label, so the preview names its kind. */}
      <MediaPreview
        open={opened}
        onOpenChange={setOpened}
        title="Plot"
        rememberAs={uuid}
      >
        {plot}
      </MediaPreview>
    </>
  );
}

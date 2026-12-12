import type * as React from "react";
import { ErrorBoundary } from "react-error-boundary";

import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GuiTextMessage } from "../WebsocketMessages";
import { GuiInputRow } from "./common";
import { HoverScrollText } from "./HoverScrollText";
import { MarkdownRenderer } from "./MarkdownRenderer";

export default function TextInputComponent({
  uuid,
  value,
  props: {
    hint,
    label,
    disabled,
    editable,
    markdown,
    multiline,
    rows,
    _source,
  },
}: GuiTextMessage) {
  const { setValue } = useGuiComponent();

  if (editable) {
    const field = {
      value,
      disabled,
      // A right-to-left value lays out, and is cut short, from its start.
      dir: "auto",
      onChange: (
        event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>,
      ) => setValue(uuid, event.currentTarget.value),
    };
    return (
      <GuiInputRow {...{ uuid, hint, label, disabled }}>
        {(control) =>
          multiline ? (
            // A fixed height, which scrolls: a box that grew with the typing
            // would push the panel down a line at a time.
            <Textarea
              {...control}
              {...field}
              rows={rows ?? 3}
              className="field-sizing-fixed min-h-0"
            />
          ) : (
            <Input {...control} {...field} />
          )
        }
      </GuiInputRow>
    );
  }

  // Markdown is blocks, taking as many lines as it has whatever `multiline`
  // says; one-line text holds to the row's 24px.
  const stacked = multiline || markdown;
  return (
    <GuiInputRow
      {...{ uuid, hint, label, disabled }}
      associateLabel={false}
      alignLabelToFirstRow={stacked}
    >
      <div
        id={uuid}
        // The well, which nothing is pressed on, as a segmented control's
        // track, is the tone for what is not the viewer's to work, as
        // opposed to the disabled tone.
        className={cn(
          "min-w-0 rounded-lg bg-(--leika-well) px-2.5 text-sm",
          stacked
            ? cn(
                // A path or URL has nowhere to break and would overflow.
                "py-2 leading-snug break-words",
                rows !== null && "overflow-y-auto",
                // Code chips stand out from the box's own tint.
                markdown
                  ? "[--typeset-code-bg:color-mix(in_oklab,var(--foreground)_7%,transparent)]"
                  : "whitespace-pre-wrap",
              )
            : "flex h-6 items-center",
        )}
        style={
          stacked && rows !== null
            ? { height: `calc(${rows} * 1lh + 1rem)` }
            : undefined
        }
        data-leika-text-reading
      >
        {markdown ? (
          <ErrorBoundary
            fallback={
              <p className="text-center">
                Leika could not render this Markdown. See the browser console
                for details.
              </p>
            }
          >
            <MarkdownRenderer>{_source}</MarkdownRenderer>
          </ErrorBoundary>
        ) : stacked ? (
          value
        ) : (
          // The ellipsis needs a box of its own inside the flex line.
          <HoverScrollText className="w-full">{value}</HoverScrollText>
        )}
      </div>
    </GuiInputRow>
  );
}

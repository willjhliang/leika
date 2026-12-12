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
      id: uuid,
      value,
      disabled,
      onChange: (
        event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>,
      ) => setValue(uuid, event.currentTarget.value),
    };
    return (
      <GuiInputRow {...{ uuid, hint, label, disabled }}>
        {multiline ? (
          // A fixed height, which scrolls: a box that grew with the typing
          // would push the panel down a line at a time.
          <Textarea
            {...field}
            rows={rows ?? 3}
            className="field-sizing-fixed min-h-0"
          />
        ) : (
          <Input {...field} />
        )}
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
        // `bg-muted` is the panel's tone for what is not the viewer's to
        // work, as opposed to the disabled tone.
        className={cn(
          "min-w-0 rounded-lg bg-muted px-2.5 text-sm",
          stacked
            ? cn(
                // A path or URL has nowhere to break and would overflow.
                "py-2 leading-snug break-words",
                rows !== null && "overflow-y-auto",
                !markdown && "whitespace-pre-wrap",
              )
            : "flex h-6 items-center",
        )}
        style={
          stacked && rows !== null
            ? { height: `calc(${rows} * 1lh + 1rem)` }
            : undefined
        }
        data-leika-text-reading
        data-leika-text-markdown={markdown || undefined}
      >
        {markdown ? (
          <ErrorBoundary
            fallback={<p className="text-center">Markdown failed to render</p>}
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

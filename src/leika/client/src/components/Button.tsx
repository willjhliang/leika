import * as React from "react";

import { useGuiComponent } from "../ControlPanel/GuiComponentContext";
import { GUI_MESSAGE_THROTTLE_MS } from "../WebsocketUtils";
import { GuiButtonMessage } from "../WebsocketMessages";
import { observePreviewWarming, requestFilePreview } from "../filePreview";
import { GuiButton, GuiButtonRow, IconHtml } from "./common";
import { HoverScrollText } from "./HoverScrollText";

export default function ButtonComponent({
  uuid,
  props: {
    disabled: disabledProp,
    label,
    text,
    hint,
    color,
    _icon_html: iconHtml,
    _hold_callback_freqs: holdFrequencies,
    _prefetch: prefetch,
    _busy: busy,
    _preview_filename: filename,
    _preview_mime_type: mimeType,
  },
}: GuiButtonMessage) {
  const { messageSender } = useGuiComponent();
  // A file button producing its file reads as disabled.
  const disabled = disabledProp || busy;

  // A preview button asks for its file once it is on screen, once per mount,
  // so a press finds the file already in the browser.
  const warmed = React.useRef(false);
  React.useEffect(() => {
    if (warmed.current) return;
    return observePreviewWarming(
      prefetch && !disabled,
      document.getElementById(uuid),
      uuid,
      (message) => {
        warmed.current = true;
        messageSender(message);
      },
    );
  }, [disabled, prefetch, uuid, messageSender]);

  const holdTimers = React.useRef<ReturnType<typeof setInterval>[]>([]);
  const stopHolding = React.useCallback(() => {
    holdTimers.current.forEach(clearInterval);
    holdTimers.current = [];
  }, []);
  // Holding ends on unmount, on new frequencies, and when disabled.
  React.useEffect(() => stopHolding, [disabled, holdFrequencies, stopHolding]);
  /** Start holding, from the pointer or a held Space or Enter; false when
   * there is nothing to hold or a hold is already running. */
  const startHolding = () => {
    if (holdFrequencies.length === 0 || holdTimers.current.length > 0)
      return false;
    for (const frequency of holdFrequencies) {
      const hold = () =>
        messageSender({ type: "GuiButtonHoldMessage", uuid, frequency });
      hold();
      holdTimers.current.push(
        setInterval(hold, Math.max(GUI_MESSAGE_THROTTLE_MS, 1000 / frequency)),
      );
    }
    return true;
  };
  const isHoldKey = (event: React.KeyboardEvent) =>
    event.key === " " || event.key === "Enter";

  return (
    <GuiButtonRow {...{ uuid, label, hint, disabled }}>
      {(button) => (
        <GuiButton
          {...button}
          color={color}
          className="w-full"
          onClick={(event) => {
            // Captured for a hold, a press released outside the button still
            // clicks it; a key's click (detail 0) has no position.
            const { left, right, top, bottom } =
              event.currentTarget.getBoundingClientRect();
            const { clientX: x, clientY: y } = event;
            if (
              event.detail > 0 &&
              (x < left || x > right || y < top || y > bottom)
            )
              return;
            if (prefetch) {
              const { requestUuid, cachedKey } = requestFilePreview(
                uuid,
                text,
                {
                  filename,
                  mimeType,
                },
              );
              messageSender(
                {
                  type: "GuiPreviewOpenMessage",
                  uuid,
                  request_uuid: requestUuid,
                  cached_key: cachedKey,
                },
                { coalesce: false },
              );
            } else {
              // Not coalesced: two presses inside one throttle window are two.
              messageSender(
                { type: "GuiUpdateMessage", uuid, updates: { value: true } },
                { coalesce: false },
              );
            }
          }}
          onPointerDown={(event) => {
            if (event.button === 0 && startHolding())
              event.currentTarget.setPointerCapture(event.pointerId);
          }}
          onPointerUp={stopHolding}
          onPointerCancel={stopHolding}
          onLostPointerCapture={stopHolding}
          // A held key repeats its keydown; the first starts holding, and
          // releasing the key, or focus leaving, stops it.
          onKeyDown={(event) => {
            if (isHoldKey(event) && !event.repeat) startHolding();
          }}
          onKeyUp={(event) => {
            if (isHoldKey(event)) stopHolding();
          }}
          onBlur={stopHolding}
          disabled={disabled}
          // Busy is the press's own passing state: the button keeps focus
          // through it, so a key press or a closed preview carries on from it.
          focusableWhenDisabled={busy}
        >
          {iconHtml === null ? null : <IconHtml html={iconHtml} />}
          <HoverScrollText>{text}</HoverScrollText>
        </GuiButton>
      )}
    </GuiButtonRow>
  );
}

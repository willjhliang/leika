import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ViewerContextContents } from "./ViewerContext";
import type { Message } from "./WebsocketMessages";
import {
  GUI_MESSAGE_THROTTLE_MS as WINDOW_MS,
  makeThrottledMessageSender,
} from "./WebsocketUtils";

function makeSender() {
  const sent: Message[] = [];
  const viewer = {
    viewportActions: { invalidateForInput: vi.fn(() => false) },
    mutable: {
      current: { sendMessage: (message: Message) => sent.push(message) },
    },
  } as unknown as ViewerContextContents;
  return { sent, viewer, ...makeThrottledMessageSender(viewer) };
}

const value = (uuid: string, value: unknown) =>
  ({ type: "GuiUpdateMessage", uuid, updates: { value } }) as Message;
const submit = (uuid: string) =>
  ({ type: "GuiFormSubmitMessage", uuid }) as Message;
const hold = (uuid: string, frequency: number) =>
  ({ type: "GuiButtonHoldMessage", uuid, frequency }) as Message;

/** A message to send; `event` is one sent with `coalesce: false`; `tick`
 * closes the window; a number checks how many have been sent so far. */
type Step = Message | { event: Message } | "tick" | number;

describe("makeThrottledMessageSender", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it.each<[string, Step[], Message[]]>([
    [
      "sends the first message straight away",
      [value("a", 1), 1],
      [value("a", 1)],
    ],
    [
      "keeps the newest reading of one control and drops the rest",
      [value("a", 1), value("a", 2), value("a", 3)],
      [value("a", 1), value("a", 3)],
    ],
    [
      // The panel shares one sender across every control it draws.
      "never lets one control's message displace another's",
      [value("opener", 0), value("a", 1), value("b", 2)],
      [value("opener", 0), value("a", 1), value("b", 2)],
    ],
    [
      // Otherwise `on_submit` reads the value from before the typing.
      "commits an edit before the submit that follows it",
      [value("open", true), value("field", "Grace"), { event: submit("form") }],
      [value("open", true), value("field", "Grace"), submit("form")],
    ],
    [
      "reports every press, including a repeat inside one window",
      [{ event: value("go", true) }, { event: value("go", true) }],
      [value("go", true), value("go", true)],
    ],
    [
      // One per frequency: a slower callback on the same button is not an
      // extra tick.
      "caps hold ticks per control rather than queueing them up",
      [hold("go", 20), hold("go", 20), hold("go", 20), hold("go", 5)],
      [hold("go", 20), hold("go", 20), hold("go", 5)],
    ],
    [
      "keeps rate-limiting across windows",
      [value("a", 1), value("a", 2), "tick", value("a", 3), 2],
      [value("a", 1), value("a", 2), value("a", 3)],
    ],
  ])("%s", (_, steps, expected) => {
    const { send, sent } = makeSender();
    for (const step of [...steps, "tick" as const]) {
      if (step === "tick") vi.advanceTimersByTime(WINDOW_MS);
      else if (typeof step === "number") expect(sent).toHaveLength(step);
      else if ("event" in step) send(step.event, { coalesce: false });
      else send(step);
    }
    expect(sent).toEqual(expected);
  });

  it("keys hostile high-cardinality updates without argument spreading", () => {
    const { send, sent } = makeSender();
    const updates = Object.fromEntries(
      Array.from({ length: 150_000 }, (_, index) => [`field-${index}`, ""]),
    );
    const message = { type: "GuiUpdateMessage", uuid: "x", updates } as Message;
    expect(() => send(message)).not.toThrow();
    expect(sent).toEqual([message]);
  });

  it("sends what was waiting when flushed, and the next at once", () => {
    // A control's last edit reaches Python though its panel goes, so the
    // edit is answered.
    const { send, sent, flush } = makeSender();
    send(value("a", 1));
    send(value("a", 2));
    flush();
    expect(sent).toEqual([value("a", 1), value("a", 2)]);
    vi.advanceTimersByTime(WINDOW_MS);
    expect(sent).toHaveLength(2);
    send(value("a", 3));
    expect(sent).toHaveLength(3);
  });

  it("does not move a deferred message onto a replacement connection", () => {
    const { viewer, send, sent } = makeSender();
    send(value("a", 1));
    send(value("a", 2));
    const replacement: Message[] = [];
    viewer.mutable.current.sendMessage = (message) => replacement.push(message);
    vi.advanceTimersByTime(WINDOW_MS);
    expect(sent).toEqual([value("a", 1), value("a", 2)]);
    expect(replacement).toEqual([]);
    send(value("a", 3));
    vi.advanceTimersByTime(WINDOW_MS);
    expect(replacement).toEqual([value("a", 3)]);
  });

  it("invalidates every local edit while sending only the latest refresh", () => {
    const { viewer, send, sent } = makeSender();
    const invalidate = vi.mocked(viewer.viewportActions.invalidateForInput);
    invalidate.mockReturnValue(true);
    for (const text of ["first", "second", "last"]) send(value("data", text));
    expect(invalidate).toHaveBeenCalledTimes(3);
    expect(sent).toHaveLength(1);
    vi.advanceTimersByTime(WINDOW_MS);
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({
      type: "GuiRefreshMessage",
      updates: { value: "last" },
      request_id: invalidate.mock.calls[2][1],
    });
  });
});

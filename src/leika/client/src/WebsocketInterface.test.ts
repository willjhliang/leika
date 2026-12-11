import { encode } from "@msgpack/msgpack";
import { describe, expect, it } from "vitest";

import { decodeHybridMessage } from "./WebsocketInterface";

/** A server frame: the payload's size, then the (here uncompressed) payload. */
function frame(messages: unknown[]): ArrayBuffer {
  const payload = encode(messages);
  const buffer = new ArrayBuffer(8 + payload.byteLength);
  new DataView(buffer).setBigUint64(0, BigInt(payload.byteLength), true);
  new Uint8Array(buffer).set(payload, 8);
  return buffer;
}

describe("decodeHybridMessage", () => {
  it("decodes a frame's messages, handing the decoder only the compressed bytes", () => {
    const update = {
      type: "GuiUpdateMessage",
      uuid: "test",
      updates: { value: 1, inline: new Uint8Array([9, 8]) },
    };
    const buffer = frame([update]);
    const calls: [number, number][] = [];
    // Like zstddec, return fresh owned bytes rather than a view of the input.
    const messages = decodeHybridMessage(buffer, {
      decode: (data, size) => {
        calls.push([data.byteLength, size]);
        return data.slice();
      },
    });
    expect(messages).toEqual([update]);
    const size = buffer.byteLength - 8;
    expect(calls).toEqual([[size, size]]);
  });
});

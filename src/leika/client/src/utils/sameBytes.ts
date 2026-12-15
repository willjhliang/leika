/** Whether two byte views hold the same bytes. */
export function sameBytes(a: ArrayBufferView, b: ArrayBufferView): boolean {
  if (a.byteLength !== b.byteLength) return false;
  const x = new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
  const y = new Uint8Array(b.buffer, b.byteOffset, b.byteLength);
  return x.every((byte, index) => byte === y[index]);
}

/** Bytes of their own for `data`, which arrives as a view into its whole
 * websocket frame and would otherwise keep that frame alive: `kept`, when it
 * is `data` or holds the same bytes, so an unchanged image is not decoded
 * again, else a copy. */
export function ownBytes(
  data: Uint8Array<ArrayBuffer>,
  kept?: Uint8Array<ArrayBuffer>,
): Uint8Array<ArrayBuffer> {
  return kept !== undefined && (data === kept || sameBytes(data, kept))
    ? kept
    : data.slice();
}

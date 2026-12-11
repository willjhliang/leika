/** Shallow array equality, for store selectors that return arrays. */
export const shallowArrayEqual = <T>(
  a: readonly T[] | undefined,
  b: readonly T[] | undefined,
): boolean =>
  a === b ||
  (a !== undefined &&
    b !== undefined &&
    a.length === b.length &&
    a.every((item, index) => item === b[index]));

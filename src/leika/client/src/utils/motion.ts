// Module-scoped so `.matches` reads stay live without re-querying. Unit tests
// import this without a window.
const reducedMotionQuery =
  typeof window !== "undefined"
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : undefined;

/** Whether the OS asks for reduced motion. */
export function prefersReducedMotion(): boolean {
  return reducedMotionQuery?.matches ?? false;
}

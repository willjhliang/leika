// Standard DOM the bundled `lib.dom` does not describe yet.
declare global {
  interface FocusOptions {
    /** Whether the focus ring is drawn. Browsers guess wrong when it is
     * omitted on a `focus()` that follows a pointer gesture. */
    focusVisible?: boolean;
  }
}

export {};

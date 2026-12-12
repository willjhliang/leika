/** The id of a GUI row's hint, which assistive technology reads as the
 * description of whatever the row's name lands on; undefined without one. */
export const hintIdOf = (uuid: string, hint: string | null | undefined) =>
  hint == null ? undefined : `${uuid}-hint`;

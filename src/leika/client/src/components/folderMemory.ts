import { persisted, tabStorage } from "../utils/persisted";

/** The most folders a tab remembers, newest kept. */
const REMEMBERED_FOLDERS = 256;

/** Folders this tab's viewer opened or closed, by uuid, newest last, so a
 * page reload shows them as they were. */
const openedHere = persisted<Readonly<Record<string, boolean>>>(
  "leika.opened-folders",
  (stored) =>
    Object.fromEntries(
      Object.entries(Object(stored))
        .filter(
          (entry): entry is [string, boolean] => typeof entry[1] === "boolean",
        )
        .slice(-REMEMBERED_FOLDERS),
    ),
  tabStorage(),
);

/** Whether the viewer left this folder open, or null if they never chose. */
export function rememberedFolder(uuid: string): boolean | null {
  return openedHere.get()[uuid] ?? null;
}

/** Remember the viewer's choice, or with null forget it, as when Python
 * opens or closes the folder itself. */
export function rememberFolder(uuid: string, opened: boolean | null): void {
  const folders = Object.entries(openedHere.get()).filter(
    ([id]) => id !== uuid,
  );
  if (opened !== null) folders.push([uuid, opened]);
  openedHere.set(Object.fromEntries(folders.slice(-REMEMBERED_FOLDERS)));
}

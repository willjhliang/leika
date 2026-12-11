import { useViewer } from "../ViewerContext";
import { useMediaQuery } from "./useMediaQuery";

export type ColorScheme = "light" | "dark";

/** The scheme in force: the Settings choice, or the OS preference under Auto.
 * Python selects the same setting, so this is the one source of dark mode. */
export function useColorScheme(): ColorScheme {
  const chosen = useViewer().useSettings((state) => state.darkMode);
  const prefersDark = useMediaQuery("(prefers-color-scheme: dark)");
  return (chosen ?? prefersDark) ? "dark" : "light";
}

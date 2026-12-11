import { useViewer } from "../ViewerContext";

export function useContainerIsEmpty(containerUuid: string): boolean {
  const viewer = useViewer();
  // The enclosing folder only depends on emptiness. Adding/reordering a child
  // in a nonempty container must not render its header and popout again.
  return viewer.useGui(
    (state) => state.childrenFromContainerUuid[containerUuid] === undefined,
  );
}

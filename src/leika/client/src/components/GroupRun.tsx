import * as React from "react";

import { SEGMENT_TRACK_CLASS } from "./segmentedStyles";

/** One run of joined controls: a segmented track holding them. */
export function GroupRun({ children }: { children: React.ReactNode }) {
  return (
    <div className={SEGMENT_TRACK_CLASS} data-leika-group-run>
      {children}
    </div>
  );
}

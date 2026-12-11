/** Splitting a row of options into runs. Shared by the button row and the
 * toggle row: the two differ in what a press means, not in how a row of them
 * is put together. */

/** Split the options into runs of controls that are joined to each other, as
 * indices into the row -- an option's place is what says which colorway it
 * wears, so the runs carry that rather than the text.
 *
 * `merge[i]` answers for the gap between option `i` and `i + 1`, so a false
 * starts a new run. One option per run means every control stands alone; one
 * run means the whole row is a single block. */
export function runsOf(options: string[], merge: boolean[]): number[][] {
  const runs: number[][] = [];
  options.forEach((_option, index) => {
    if (index > 0 && merge[index - 1]) runs[runs.length - 1].push(index);
    else runs.push([index]);
  });
  return runs;
}

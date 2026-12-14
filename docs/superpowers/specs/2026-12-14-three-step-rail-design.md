# Three-step rail, no termbase progress

## Intent

The termbase progress bar no longer makes sense, and the *Project* step repeats what creating and editing a
project already does on *Projects*. The rail becomes **1 Source texts**, **2 Terminology**, **3 Validate**, and the
job no longer tracks how much of the termbase is settled.

## Goals

- **Rail:** three steps, renumbered. *Texts* is renamed *Source texts*.
- **No job-level termbase progress:**
  - the bar under Terminology's number is removed;
  - *{settled} of {total} settled* and its bar leave the context header;
  - Terminology is never ticked;
  - in the rail's tree, *Terms & translations* shows the number of entries (`57`) instead of `41/57`.
- **No Project step or Overview screen.** An empty address, an unknown one and an old `#/overview` link open
  *Source texts* (`#/sources`). With no project it shows the usual *Choose a project* state; the first-run
  checklist is unchanged.

## Non-goals

- The termbase screen keeps *{settled} of {total} settled* and *All* / *To settle (n)*: they work on the list.
  What "settled" means does not change.
- No change to *Projects*, to the headings on *Sources*, or to the status bar and job progress bars.
- No replacement for the Overview's summary. The newest saved validation stays listed on *Validate*.

## Approaches

- **A, remove the bars only:** keeps the header text, the tree's `41/57` and the tick. Smallest change, but still
  presents "all settled" as the goal.
- **B, remove job-level progress (picked):** the above goes; the counts stay only on the termbase screen.

## Calls made here

- Below 900 px the first step's short label is *Texts* (*Source texts* does not fit in 56 px), with the full name
  for screen readers, as Terminology already does with *Terms*.
- *Source texts* keeps its tick once the Source side has a document; *Validate* is still never ticked.
- Code and strings only the Overview or the progress used are deleted, including the fetch of the newest saved
  validation in the progress store. The `texts` step id can stay.

## Done when

- Unit and e2e tests cover the three steps, the absence of the bars and the default screen, and pass; the Overview
  tests are deleted.
- `README.md`, `docs/interface.md`, `docs/getting-started.md` (and `docs/termbase.md` where it mentions the step)
  describe the three steps, and no longer mention the Overview or the header progress.

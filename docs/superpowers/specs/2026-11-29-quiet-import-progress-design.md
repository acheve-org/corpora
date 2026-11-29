# Quieter import progress and a sortable Added column — design

## Why

Importing a batch fills the top of Sources with a list of up to 8 jobs that never goes away. It pushes the table
down and can't be closed. Separately, the user wants to see the most recently imported documents first.

## Goals

- Replace the permanent job list with one compact summary chip in the Sources toolbar.
- Keep the near-duplicate decision (Import anyway / Replace / Skip) reachable, and make it noticeable.
- Show when each document was imported and sort by it, newest first by default.

Non-goals: no change to how jobs run on the server; no database migration.

## Findings

- `documents.added` (UTC, `YYYY-MM-DD HH:MM:SS`, `DEFAULT CURRENT_TIMESTAMP`) already exists and is returned by
  `GET /api/corpora/{id}/documents`. It was only shown in the side panel.
- Jobs live in server memory; Sources reads the per-corpus job list from `jobLogs` (lib/jobs).

## Approaches

1. **Summary chip in the Sources toolbar with a popover** (picked). Close to the documents it concerns, and
   decisions stay one click away.
2. Summary in the app status bar. It already shows "N background jobs running", but it's far from the table, and
   a near-duplicate decision there would feel detached from the corpus.
3. Keep the list and add a close button. This is the smallest change, but it still pushes the table down during
   every batch.

## Design

- **Chip** (`lib/ui/ImportSummary.svelte`), after the size gauge in the toolbar:
  - jobs queued or running: "Importing 3 of 5" (or "Re-annotating …" when only re-annotation jobs are listed);
  - a held near-duplicate: amber "1 needs a decision". The popover opens by itself the first time a held job
    appears;
  - all finished: "4 done, 1 failed" (the failed part only when there are failures), with a × to dismiss.
    With no failures it dismisses itself after 15 s.
- **Popover**: the per-job rows (label, progress, state) and the near-duplicate block with its three buttons. It
  closes on Esc, an outside click or ×, using the existing `dismiss` action.
- **Dismissal** is remembered per corpus in `lib/jobs` as the highest job id dismissed, so leaving and coming back
  to Sources doesn't bring an old batch back. A new job (higher id) shows the chip again.
- **Added column** in the Sources table: local date and time, sortable, and the table opens sorted by Added,
  newest first. The value stays the raw UTC string for sorting, and it's displayed in local time.

## Left to the builder

The exact wording in en/es/it, and the styling that follows the existing tokens.

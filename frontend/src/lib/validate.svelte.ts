import { reportRun } from './analysis.svelte';
import type { HitKind, Range } from './highlight';
import type { ValidationFlag, ValidationReport, ValidationRow } from './types';

/** The validation of a translation (Validate screen): its report survives leaving the screen, like Job's. */
export const validation = reportRun<ValidationReport>();

/** The flags that ask for a look, in the order the summary chips and the table list them. */
export const WARNING_FLAGS: readonly ValidationFlag[] = ['missing', 'forbidden used', 'mixed'];
/** Every chip of the summary: the warnings, then the rows as expected and those not settled (shown when any). */
export const SUMMARY_FLAGS: readonly ValidationFlag[] = [...WARNING_FLAGS, 'as expected', 'not settled'];

/** The i18n key of a flag's label. */
export const flagKey = (f: ValidationFlag): string =>
  ({
    'forbidden used': 'val.flag.forbidden',
    missing: 'val.flag.missing',
    mixed: 'val.flag.mixed',
    'as expected': 'val.flag.ok',
    'not settled': 'val.flag.unsettled',
  })[f];

export type RowFilter = 'flagged' | 'all';

/** The rows the table shows: under `flagged` only the three warning flags. The server's order is kept. */
export function visibleRows(rows: ValidationRow[], filter: RowFilter): ValidationRow[] {
  return filter === 'all' ? rows : rows.filter((r) => WARNING_FLAGS.includes(r.flag));
}

// A mark of the translation as the highlight shows it: approved as a termbase hit, forbidden struck, a variant
// underlined (dotted, like a likely equivalent).
const KIND: Record<'term' | 'forbidden' | 'variant', HitKind> = { term: 'term', forbidden: 'forbidden', variant: 'equiv' };

/**
 * The paragraphs of the translation that hold a translation of one entry, with only that entry's marks, and how
 * many places (marks) there are.
 */
export function highlightsOf(
  report: ValidationReport,
  conceptId: number,
): { paragraphs: { text: string; ranges: Range[] }[]; places: number } {
  let places = 0;
  const paragraphs = [];
  for (const p of report.highlights ?? []) {
    const ranges = p.marks
      .filter((m) => m.concepts.includes(conceptId))
      .map((m) => ({ start: m.start, end: m.end, kind: KIND[m.kind] }));
    if (!ranges.length) continue;
    places += ranges.length;
    paragraphs.push({ text: p.text, ranges });
  }
  return { paragraphs, places };
}

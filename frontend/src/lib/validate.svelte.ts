import { reportRun } from './analysis.svelte';
import type { HitKind, Range } from './highlight';
import { t } from './i18n';
import type { ValidationFlag, ValidationMarkKind, ValidationReport, ValidationRow } from './types';

/**
 * The validation of a translation (Validate screen): its report survives leaving the screen, like Job's, and
 * switching between the project's sides (it is about the project, not one side).
 */
export const validation = reportRun<ValidationReport>('project');

interface Labelled {
  source_label: string;
  translation_label: string;
  source_words?: number | null;
  translation_pasted?: boolean;
}

/** What the source of a report was, in the interface language: a document title, or a pasted passage. */
export function sourceLabel(r: Labelled): string {
  if (r.source_words == null) return r.source_label;
  return t(r.source_words === 1 ? 'val.label.passage1' : 'val.label.passage', { n: r.source_words });
}
/** What the translation of a report was, in the interface language: a file name, or pasted text. */
export function translationLabel(r: Labelled): string {
  return r.translation_pasted ? t('val.label.pasted') : r.translation_label;
}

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

/** When a report was saved, as the saved reports list it (the stored timestamp, to the minute). */
export const savedAt = (iso: string): string => iso.slice(0, 16).replace('T', ' ');

/** The summary chips of a validation: every flag, `not settled` only when there is one. */
export const summaryChips = (summary: Partial<Record<ValidationFlag, number>>): { flag: ValidationFlag; n: number }[] =>
  SUMMARY_FLAGS.filter((f) => f !== 'not settled' || (summary[f] ?? 0) > 0).map((f) => ({ flag: f, n: summary[f] ?? 0 }));

/** The summary chips as one line (`2 missing · 1 forbidden used · …`), as saved reports are listed. */
export const summaryLine = (summary: Partial<Record<ValidationFlag, number>>): string =>
  summaryChips(summary).map((c) => `${c.n} ${t(flagKey(c.flag))}`).join(' · ');

export type RowFilter = 'flagged' | 'all';

/** The rows the table shows: under `flagged` only the three warning flags. The server's order is kept. */
export function visibleRows(rows: ValidationRow[], filter: RowFilter): ValidationRow[] {
  return filter === 'all' ? rows : rows.filter((r) => WARNING_FLAGS.includes(r.flag));
}

// A mark of the translation as the highlight shows it: approved as a termbase hit, forbidden struck, a variant
// underlined (dotted, like a likely equivalent).
const KIND: Record<ValidationMarkKind, HitKind> = { term: 'term', forbidden: 'forbidden', variant: 'equiv' };

/**
 * The paragraphs of the translation that hold a translation of one entry, with only that entry's marks (each as
 * that entry judges it: one word may be approved for one entry and forbidden for another), and how many places
 * (marks) there are.
 */
export function highlightsOf(
  report: ValidationReport,
  conceptId: number,
): { paragraphs: { text: string; ranges: Range[] }[]; places: number } {
  let places = 0;
  const paragraphs = [];
  for (const p of report.highlights ?? []) {
    const ranges = p.marks
      .filter((m) => m.concepts.includes(conceptId) && m.kinds[conceptId])
      .map((m) => ({ start: m.start, end: m.end, kind: KIND[m.kinds[conceptId]] }));
    if (!ranges.length) continue;
    places += ranges.length;
    paragraphs.push({ text: p.text, ranges });
  }
  return { paragraphs, places };
}

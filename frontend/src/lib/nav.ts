import type { ScreenId } from './routes';
import type { Side } from './types';

export type StepId = 'project' | 'texts' | 'termbase' | 'validate' | 'settings';

export interface Step {
  id: StepId;
  /** i18n key of the step name */
  label: string;
  /** The step's number in the job (Settings has none). */
  n?: 1 | 2 | 3 | 4;
  /** Placed at the foot of the rail. */
  bottom?: boolean;
}

/** The rail: the four steps of the translation job, then Settings (short labels: they must fit the 56px rail). */
export const STEPS: readonly Step[] = [
  { id: 'project', label: 'nav.step.project', n: 1 },
  { id: 'texts', label: 'nav.step.texts', n: 2 },
  { id: 'termbase', label: 'nav.step.termbase', n: 3 },
  { id: 'validate', label: 'nav.validate', n: 4 },
  { id: 'settings', label: 'nav.step.settings', bottom: true },
];

/** The tools of an *Analysis* area, the same on both sides (hidden and aligned-only ones included). */
export const ANALYSIS_TOOLS: readonly ScreenId[] = [
  'frequency', 'concordance', 'collocations', 'ngrams', 'dispersion', 'keyness', 'cloud', 'related',
  'equivalents', 'lookup',
];

/** Step 3's tools on the Source side (the texts to translate). */
export const SOURCE_TOOLS: readonly ScreenId[] = ANALYSIS_TOOLS;

/** Step 3's tools on the Target side: its documents first (the Sources screen for that side), *Target terms* last. */
export const TARGET_TOOLS: readonly ScreenId[] = ['sources', ...ANALYSIS_TOOLS, 'candidates'];

/** Step 3's screens that cover both sides. */
export const SHARED_TOOLS: readonly ScreenId[] = ['termbase', 'translations'];

/** Screens shown for one side of the project. */
export const SIDED_SCREENS: readonly ScreenId[] = [
  ...new Set<ScreenId>([...SOURCE_TOOLS, ...TARGET_TOOLS, 'sources-add', 'sources-read']),
];

/** A place in step 3: what the rail's tree links to. */
export type AreaId =
  | 'source-analysis' | 'target-documents' | 'target-analysis' | 'target-terms' | 'entries' | 'translations';

export type GroupId = 'source' | 'target' | 'termbase';

/** Step 3's areas, grouped by side, in the tree's order. */
export const AREA_GROUPS: readonly { id: GroupId; areas: readonly AreaId[] }[] = [
  { id: 'source', areas: ['source-analysis'] },
  { id: 'target', areas: ['target-documents', 'target-analysis', 'target-terms'] },
  { id: 'termbase', areas: ['entries', 'translations'] },
];

/** The screens of the steps other than step 3. */
const FIXED_TABS: Record<Exclude<StepId, 'termbase'>, readonly ScreenId[]> = {
  project: ['overview'],
  texts: ['sources'],
  validate: ['validate', 'check'],
  settings: ['languages', 'projects', 'trash'],
};

/** Extra screens with a link back to the screen they come from. */
export const BACK_LINKS: Partial<Record<ScreenId, ScreenId>> = {
  'sources-add': 'sources',
  'sources-read': 'sources',
};

/** Screens shown only when the current corpus is aligned. */
export const ALIGNED_ONLY: readonly ScreenId[] = ['equivalents', 'lookup'];

/** Tabs hidden for now, whatever the corpus: aligned texts cannot be added to a project yet (their screens stay). */
export const HIDDEN_TABS: readonly ScreenId[] = ['equivalents', 'lookup'];

/** Screens whose results the document filter (the scope) applies to: the control is shown in the header there. */
export const SCOPE_SCREENS: readonly ScreenId[] = [
  'concordance', 'collocations', 'ngrams', 'frequency', 'dispersion', 'keyness', 'cloud', 'related',
  'equivalents', 'lookup',
];

const SOURCES_PAGES: readonly ScreenId[] = ['sources', 'sources-add', 'sources-read'];

/** The step a screen belongs to: the documents are step 2 on the Source side (or with no side), step 3 on the Target side. */
export function stepOf(screen: ScreenId, side: Side | null): StepId {
  if (SOURCES_PAGES.includes(screen)) return side === 'target' ? 'termbase' : 'texts';
  if (SOURCE_TOOLS.includes(screen) || TARGET_TOOLS.includes(screen) || SHARED_TOOLS.includes(screen)) {
    return 'termbase';
  }
  for (const [step, tabs] of Object.entries(FIXED_TABS)) if (tabs.includes(screen)) return step as StepId;
  return 'project';
}

/** Every tab of a step on a side, hidden ones included. */
export function allStepTabs(step: StepId, side: Side): readonly ScreenId[] {
  if (step === 'termbase') return [...(side === 'target' ? TARGET_TOOLS : SOURCE_TOOLS), ...SHARED_TOOLS];
  return FIXED_TABS[step];
}

const shown = (tabs: readonly ScreenId[], aligned: boolean): ScreenId[] =>
  tabs.filter((t) => !HIDDEN_TABS.includes(t) && (aligned || !ALIGNED_ONLY.includes(t)));

/** The tabs a step shows on a side: hidden and (for a corpus that is not aligned) aligned-only screens left out. */
export function stepTabs(step: StepId, side: Side, aligned: boolean): ScreenId[] {
  return shown(allStepTabs(step, side), aligned);
}

/** The tools an *Analysis* area lists: as `stepTabs`, hidden and aligned-only screens left out. */
export function analysisTools(aligned: boolean): ScreenId[] {
  return shown(ANALYSIS_TOOLS, aligned);
}

/** The step-3 area a screen shows on a side; null for a screen that is in none (another step, Source candidates). */
export function areaOf(screen: ScreenId, side: Side): AreaId | null {
  if (screen === 'termbase') return 'entries';
  if (screen === 'translations') return 'translations';
  if (ANALYSIS_TOOLS.includes(screen)) return side === 'target' ? 'target-analysis' : 'source-analysis';
  if (side !== 'target') return null;
  if (screen === 'candidates') return 'target-terms';
  return SOURCES_PAGES.includes(screen) ? 'target-documents' : null;
}

/** The same tool on another side if that side has it, otherwise that side's first tool. */
export function toolOnSide(screen: ScreenId, side: Side): ScreenId {
  const tools = side === 'target' ? TARGET_TOOLS : SOURCE_TOOLS;
  if (tools.includes(screen)) return screen;
  return side === 'target' ? 'sources' : 'frequency';
}

/**
 * Indices of the tabs to show (ascending) given each tab's width, the room available and the width of the
 * "More" button. Everything is shown if it fits; otherwise room is kept for More and for the pinned tabs (never
 * folded), the others fill the rest in order, and the active tab is always shown, replacing the last one that fit
 * (and more, if it is wider).
 */
export function fitTabs(
  widths: number[],
  available: number,
  active: number,
  moreWidth: number,
  pinned: number[],
): number[] {
  const all = widths.map((_, i) => i);
  if (widths.reduce((a, b) => a + b, 0) <= available) return all;
  const isPinned = (i: number) => pinned.includes(i);
  let room = available - moreWidth - pinned.reduce((sum, i) => sum + (widths[i] ?? 0), 0);
  const fitted: number[] = [];
  for (const i of all) {
    if (isPinned(i)) continue;
    if (widths[i] > room) break;
    room -= widths[i];
    fitted.push(i);
  }
  if (active >= 0 && !isPinned(active) && !fitted.includes(active)) {
    if (fitted.length) fitted.pop();
    fitted.push(active);
    // The swapped-in tab may be wider than the one it replaced: drop others until it fits with More.
    const total = () =>
      [...fitted, ...pinned].reduce((sum, i) => sum + (widths[i] ?? 0), 0) + moreWidth;
    while (total() > available) {
      const drop = fitted.filter((i) => i !== active).pop();
      if (drop === undefined) break;
      fitted.splice(fitted.indexOf(drop), 1);
    }
  }
  return [...new Set([...fitted, ...pinned.filter((i) => i >= 0 && i < widths.length)])].sort((a, b) => a - b);
}

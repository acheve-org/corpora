import { SOURCE_TOOLS, STEPS, TARGET_TOOLS, allStepTabs, stepOf, toolOnSide, type StepId } from './nav';
import { corpusStore } from './corpus.svelte';
import { sideOf } from './projects.svelte';
import type { Side } from './types';

export type ScreenId =
  | 'overview'
  | 'sources'
  | 'sources-add'
  | 'sources-read'
  | 'languages'
  | 'projects'
  | 'concordance'
  | 'collocations'
  | 'ngrams'
  | 'frequency'
  | 'dispersion'
  | 'keyness'
  | 'cloud'
  | 'equivalents'
  | 'lookup'
  | 'related'
  | 'termbase'
  | 'translations'
  | 'candidates'
  | 'check'
  | 'job'
  | 'validate'
  | 'trash';

export const SCREENS: readonly ScreenId[] = [
  'overview', 'sources', 'sources-add', 'sources-read', 'languages', 'projects', 'concordance', 'collocations', 'ngrams', 'frequency',
  'dispersion', 'keyness', 'cloud', 'equivalents', 'lookup', 'related', 'termbase', 'translations', 'candidates', 'check', 'job', 'validate',
  'trash',
];

/** Screens whose address is not their id. */
const PATHS: Partial<Record<ScreenId, string>> = { 'sources-add': 'sources/add', 'sources-read': 'sources/read' };
const BY_PATH: Record<string, ScreenId> = {
  base: 'languages', // the old Base corpora address
  ...Object.fromEntries(Object.entries(PATHS).map(([screen, path]) => [path, screen as ScreenId])),
};

function parse(hash: string): { screen: ScreenId; params: Record<string, string> } {
  const m = hash.replace(/^#\/?/, '');
  const q = m.indexOf('?');
  const name = q < 0 ? m : m.slice(0, q);
  const query = q < 0 ? '' : m.slice(q + 1);
  const wanted = BY_PATH[name] ?? name;
  const screen = (SCREENS as readonly string[]).includes(wanted) ? (wanted as ScreenId) : 'overview';
  return { screen, params: Object.fromEntries(new URLSearchParams(query)) };
}

/** `#/screen?params`, empty params left out. */
export function hrefFor(screen: ScreenId, params: Record<string, string> = {}): string {
  const q = Object.entries(params)
    .filter(([, v]) => v !== '' && v != null)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
    .join('&');
  return `#/${PATHS[screen] ?? screen}${q ? `?${q}` : ''}`;
}

const toolsOf = (side: Side): readonly ScreenId[] => (side === 'target' ? TARGET_TOOLS : SOURCE_TOOLS);

/** The side a route is on: its `side` param, otherwise the working corpus's side (Source when it has none). */
export function sideOfRoute(params: Record<string, string>): Side {
  if (params.side === 'source' || params.side === 'target') return params.side;
  return sideOf(corpusStore.current) ?? 'source';
}

const initial = parse(window.location.hash);

export const route = $state<{ screen: ScreenId; params: Record<string, string> }>({
  screen: initial.screen,
  params: initial.params,
});

// The params each screen was last shown with (in memory), so the rail can bring a screen
// back as it was left: its autoRun then restores the search.
const lastParams = $state<Partial<Record<ScreenId, Record<string, string>>>>({});

// The screen last shown in each step (in memory); an unvisited step starts at its first tab
// (step 3 on the Source side). Step 3 also remembers its last tool on each side, and its last side.
// Params are kept per step too: the documents screen is in step 2 on the Source side and in step 3 on the Target side.
type Visit = { screen: ScreenId; params: Record<string, string> };
const lastScreen = $state<Record<StepId, Visit>>(
  Object.fromEntries(STEPS.map((s) => [s.id, { screen: allStepTabs(s.id, 'source')[0], params: {} }])) as Record<
    StepId,
    Visit
  >,
);
const lastTool = $state<Record<Side, Visit>>({
  source: { screen: 'frequency', params: {} },
  target: { screen: 'sources', params: {} },
});
const memory = $state<{ side: Side }>({ side: 'source' });

function remember(screen: ScreenId, params: Record<string, string>): void {
  lastParams[screen] = params;
  const side = sideOfRoute(params);
  const step = stepOf(screen, side);
  if (!allStepTabs(step, side).includes(screen)) return; // the extras (Add documents, Read) are not tabs
  lastScreen[step] = { screen, params };
  if (step === 'termbase' && toolsOf(side).includes(screen)) {
    lastTool[side] = { screen, params };
    memory.side = side;
  }
}

remember(initial.screen, initial.params);

function sync(): void {
  const r = parse(window.location.hash);
  route.screen = r.screen;
  route.params = r.params;
  remember(r.screen, r.params);
}

window.addEventListener('hashchange', sync);

export function go(screen: ScreenId, params: Record<string, string> = {}): void {
  window.location.hash = hrefFor(screen, params);
  sync();
}

/** Like `go`, but replaces the current history entry (e.g. to drop a one-shot param). */
export function replace(screen: ScreenId, params: Record<string, string> = {}): void {
  history.replaceState(history.state, '', hrefFor(screen, params));
  sync();
}

/** The rail link of a screen: with the params it was last shown with, if any. */
export const screenHref = (screen: ScreenId): string => hrefFor(screen, lastParams[screen] ?? {});

/** The rail link of a step: its last screen, with the params that screen was last shown with. */
export const stepHref = (step: StepId): string => hrefFor(lastScreen[step].screen, lastScreen[step].params);

/** The side step 3 was last on (Source until a side tool is opened). */
export const lastSide = (): Side => memory.side;

/**
 * The step-3 link for a side: the same tool on that side when a step-3 side tool is open (its query is not carried over:
 * the other side is another language), otherwise that side's last tool. It always carries `side`.
 */
export function sideHref(side: Side): string {
  const here = route.screen;
  const onTool =
    (SOURCE_TOOLS.includes(here) || TARGET_TOOLS.includes(here)) &&
    stepOf(here, sideOfRoute(route.params)) === 'termbase';
  if (onTool) return hrefFor(toolOnSide(here, side), { side });
  const last = lastTool[side];
  return hrefFor(last.screen, { ...last.params, side });
}

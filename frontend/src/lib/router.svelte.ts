import {
  ANALYSIS_TOOLS, SHARED_TOOLS, SIDED_SCREENS, SOURCE_TOOLS, STEPS, TARGET_TOOLS, allStepTabs, stepOf, toolOnSide,
  type AreaId, type StepId,
} from './nav';
import { hrefFor, parse, type ScreenId } from './routes';
import { CORPUS_CHANGED, corpusStore, followRoute } from './corpus.svelte';
import { sideOf } from './projects.svelte';
import type { Side } from './types';

export { SCREENS, hrefFor, type ScreenId } from './routes';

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
// Each side's last analysis tool: unlike `lastTool`, Documents and Target terms don't replace it.
const lastAnalysis = $state<Record<Side, Visit>>({
  source: { screen: 'frequency', params: {} },
  target: { screen: 'frequency', params: {} },
});
const memory = $state<{ side: Side }>({ side: 'source' });

function remember(screen: ScreenId, params: Record<string, string>): void {
  lastParams[screen] = params;
  const side = sideOfRoute(params);
  const step = stepOf(screen, side);
  if (!allStepTabs(step, side).includes(screen)) return; // the extras (Add documents, Read) are not tabs
  lastScreen[step] = { screen, params };
  // Only a side tool sets the side: a shared tool (Termbase, Translations) covers both, so a `side` in its URL
  // is ignored here, and the last side stays the one of the last side tool opened.
  if (step === 'termbase' && toolsOf(side).includes(screen)) {
    lastTool[side] = { screen, params };
    memory.side = side;
    if (ANALYSIS_TOOLS.includes(screen)) lastAnalysis[side] = { screen, params };
  }
}

remember(initial.screen, initial.params);

// Params that name something of one project (an entry on the bench, a document): another project has none of them.
const PROJECT_IDS = ['concept', 'doc'];

const withoutIds = (params: Record<string, string>): Record<string, string> =>
  Object.fromEntries(Object.entries(params).filter(([k]) => !PROJECT_IDS.includes(k)));

// The project of the last corpus selected with one; undefined until one is on this page load.
let lastProject: number | null | undefined;

/**
 * On a project change the remembered links (the rail's, the overview's *Continue*) drop the previous project's ids.
 * The previous project is the one last seen here, not looked up from the corpus left (a deleted project's corpora are
 * gone from the list by then); no project in between (the last one deleted) does not reset it. The first project of a
 * page load drops nothing: a deep link's ids are its own.
 */
function forgetProjectIds(e: Event): void {
  const { id } = (e as CustomEvent<{ id: number | null; from: number | null }>).detail ?? {};
  const project = corpusStore.list.find((c) => c.id === id)?.project_id ?? null;
  if (project === null) return;
  const previous = lastProject;
  lastProject = project;
  if (previous === undefined || previous === project) return;
  for (const key of Object.keys(lastParams) as ScreenId[]) lastParams[key] = withoutIds(lastParams[key] ?? {});
  const visits = [lastScreen, lastTool, lastAnalysis].flatMap((record) => Object.values(record));
  for (const v of visits) v.params = withoutIds(v.params);
}

window.addEventListener(CORPUS_CHANGED, forgetProjectIds);

// A screen with unsaved work (the text editor) can hold the user on it: `false` from the guard cancels the move.
let leaveGuard: (() => boolean) | null = null;

/** Sets (or, with null, clears) the guard asked before the route changes. */
export function setLeaveGuard(guard: (() => boolean) | null): void {
  leaveGuard = guard;
}

const mayLeave = (): boolean => leaveGuard === null || leaveGuard();
// The address `go` already asked about: its own hashchange doesn't ask again.
let approved: string | null = null;

function sync(): void {
  // The working corpus follows the new address before the screen is rebuilt for it: a remounted screen's autoRun then
  // waits for that side's corpus (`select` clears `loaded` at once) instead of running on the side being left.
  followRoute();
  const r = parse(window.location.hash);
  route.screen = r.screen;
  route.params = r.params;
  remember(r.screen, r.params);
}

window.addEventListener('hashchange', (e: HashChangeEvent) => {
  const asked = approved !== null && approved === window.location.hash;
  approved = null;
  if (!asked && !mayLeave()) {
    // stay: put the address back without a new history entry (and without another hashchange)
    history.replaceState(history.state, '', new URL(e.oldURL).hash || '#');
    return;
  }
  sync();
});

/**
 * The side is part of a side-scoped screen's address, not one of its options: a screen saving its own options
 * (`go(route.screen, options)`) keeps the side it is on.
 */
function keepSide(screen: ScreenId, params: Record<string, string>): Record<string, string> {
  const side = route.params.side;
  if (screen !== route.screen || !SIDED_SCREENS.includes(screen) || 'side' in params || !side) return params;
  return { ...params, side };
}

export function go(screen: ScreenId, params: Record<string, string> = {}): void {
  if (!mayLeave()) return;
  const href = hrefFor(screen, keepSide(screen, params));
  window.location.hash = href;
  approved = window.location.hash;
  sync();
}

/** Like `go`, but replaces the current history entry (e.g. to drop a one-shot param). */
export function replace(screen: ScreenId, params: Record<string, string> = {}): void {
  history.replaceState(history.state, '', hrefFor(screen, keepSide(screen, params)));
  sync();
}

/** The rail link of a screen: with the params it was last shown with, if any. */
export const screenHref = (screen: ScreenId): string => hrefFor(screen, lastParams[screen] ?? {});

/**
 * The rail link of a step: its last screen, with the params that screen was last shown with. Step 2 is always on the
 * Source side, and step 3's side tools on the side last used there, so the link lands on a definite side; a shared
 * tool (Termbase, Translations) carries none.
 */
export function stepHref(step: StepId): string {
  const { screen, params } = lastScreen[step];
  if (step === 'texts') return hrefFor(screen, { ...params, side: 'source' });
  if (step === 'termbase' && !SHARED_TOOLS.includes(screen)) return hrefFor(screen, { ...params, side: memory.side });
  return hrefFor(screen, params);
}

/**
 * A step-3 tab on a side: a side tool carries that side, and the options it was last shown with only when they
 * were on that side (the other side is another language); any other screen is its `screenHref`.
 */
export function tabHref(screen: ScreenId, side: Side): string {
  if (!SIDED_SCREENS.includes(screen)) return screenHref(screen);
  const last = lastParams[screen] ?? {};
  return hrefFor(screen, sideOfRoute(last) === side ? { ...last, side } : { side });
}

/** The link of a step-3 area: an *Analysis* area opens the tool last used on its side, as it was left. */
export function areaHref(area: AreaId): string {
  const analysis = (side: Side): string => {
    const { screen, params } = lastAnalysis[side];
    return hrefFor(screen, { ...params, side });
  };
  switch (area) {
    case 'source-analysis':
      return analysis('source');
    case 'target-analysis':
      return analysis('target');
    case 'target-documents':
      return tabHref('sources', 'target');
    case 'target-terms':
      return tabHref('candidates', 'target');
    case 'entries':
      return screenHref('termbase');
    case 'translations':
      return screenHref('translations');
  }
}

/** The side the current page is on, as params: for links between a side's pages (Sources, Add documents, Read). */
export const sideParams = (): Record<string, string> => ({ side: sideOfRoute(route.params) });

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

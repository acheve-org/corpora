/** Addresses: the screens and how a `#/screen?params` hash maps to one (no state, so any module can read the URL). */

export type ScreenId =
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
  | 'candidates'
  | 'dropped'
  | 'check'
  | 'validate'
  | 'trash';

export const SCREENS: readonly ScreenId[] = [
  'sources',
  'sources-add',
  'sources-read',
  'languages',
  'projects',
  'concordance',
  'collocations',
  'ngrams',
  'frequency',
  'dispersion',
  'keyness',
  'cloud',
  'equivalents',
  'lookup',
  'related',
  'termbase',
  'candidates',
  'dropped',
  'check',
  'validate',
  'trash',
];

/** Screens whose address is not their id. */
const PATHS: Partial<Record<ScreenId, string>> = { 'sources-add': 'sources/add', 'sources-read': 'sources/read' };
const BY_PATH: Record<string, ScreenId> = {
  base: 'languages', // the old Base corpora address
  translations: 'termbase', // the old Translations screen, now part of the termbase
  ...Object.fromEntries(Object.entries(PATHS).map(([screen, path]) => [path, screen as ScreenId])),
};

export function parse(hash: string): { screen: ScreenId; params: Record<string, string> } {
  const m = hash.replace(/^#\/?/, '');
  const q = m.indexOf('?');
  const name = q < 0 ? m : m.slice(0, q);
  const query = q < 0 ? '' : m.slice(q + 1);
  const wanted = BY_PATH[name] ?? name;
  // An empty address, or one of no screen (the old overview), opens the Source texts.
  if (!(SCREENS as readonly string[]).includes(wanted)) return { screen: 'sources', params: { side: 'source' } };
  const screen = wanted as ScreenId;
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

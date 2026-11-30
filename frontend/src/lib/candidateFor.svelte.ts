import { corpusStore } from './corpus.svelte';
import { t } from './i18n';
import { messages } from './messages.svelte';
import { reloadProgress } from './progress.svelte';
import { projectOf } from './projects.svelte';
import { hrefFor } from './routes';
import { addCandidate } from './translations.svelte';

/**
 * *Add as candidate for…*: on the Target side a word becomes a candidate translation of an existing termbase entry
 * (never a new source term). The picker (`CandidateForDialog`, mounted once in App) reads this state.
 */
export const candidateFor = $state<{ open: boolean; word: string; chosen: number | null }>({
  open: false,
  word: '',
  chosen: null,
});

/** Fired on `window` after the picker added a word as a candidate (`detail: { word, concept }`), so lists can update. */
export const CANDIDATE_ADDED = 'candidate-added';

/** The entry last opened on the Translations bench in this session: the picker's default choice. */
export let lastBenchConcept: number | null = null;

export function setLastBenchConcept(id: number): void {
  lastBenchConcept = id || null;
}

/** Opens the picker for `word` (trimmed). Needs a working project. */
export function openCandidateFor(word: string): void {
  const w = word.replace(/\s+/g, ' ').trim();
  if (!w) return;
  if (!projectOf(corpusStore.current)) {
    messages.say(t('corpus.selectFirst'), 'err');
    return;
  }
  candidateFor.word = w;
  candidateFor.chosen = null;
  candidateFor.open = true;
}

/**
 * Adds the picker's word as a candidate of the chosen entry (`entry` is its source term, for the message). The server
 * applies its rules (fills the empty row first, at most 10, no duplicate in any case); a refusal is said as an error
 * and the picker stays open. Returns true when it was added (the picker then closes).
 */
export async function addToChosen(entry: string): Promise<boolean> {
  const project = projectOf(corpusStore.current);
  const concept = candidateFor.chosen;
  const word = candidateFor.word;
  if (!project || concept === null || !word) return false;
  try {
    await addCandidate(project.id, concept, word);
  } catch (err) {
    messages.say(err instanceof Error ? err.message : String(err), 'err');
    return false;
  }
  candidateFor.open = false;
  window.dispatchEvent(new CustomEvent(CANDIDATE_ADDED, { detail: { word, concept } }));
  messages.say(t('cf.added', { word, entry }), 'ok', {
    label: t('cf.openBench'),
    href: hrefFor('translations', { concept: String(concept) }),
  });
  void reloadProgress(); // the entry's candidate count changed
  return true;
}

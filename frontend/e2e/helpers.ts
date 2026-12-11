import { basename, extname } from 'node:path';
import { expect, type APIRequestContext, type Page } from '@playwright/test';

export const escapeRegExp = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** A name no other test (or earlier run on the shared database) has used. */
export function unique(prefix: string): string {
  return `${prefix} ${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
}

export type Side = 'source' | 'target';

/** What `POST /api/projects` returns: the project and the corpora of its two sides. */
export interface MadeProject {
  id: number;
  source_corpus_id: number;
  target_corpus_id: number;
}

/**
 * Creates a project through the API, translating from `src` into `tgt` (Spanish into Italian by
 * default: the languages globalSetup installs). The name must be unique: use `unique()`.
 */
export async function createProject(
  request: APIRequestContext,
  { name, src = 'es', tgt = 'it', notes = '' }: { name: string; src?: string; tgt?: string; notes?: string },
): Promise<MadeProject> {
  const made = await request.post('/api/projects', { data: { name, notes, src_lang: src, tgt_lang: tgt } });
  expect(made.ok(), await made.text()).toBeTruthy();
  return made.json();
}

/**
 * Creates a project through the API (the page then loads it), picks it in the Projects list,
 * and returns its name. The database is shared by the whole run, so the name is unique.
 */
export async function newProject(page: Page, prefix = 'Project'): Promise<string> {
  const name = unique(prefix);
  await createProject(page.request, { name });
  await page.goto('/#/projects');
  await page.reload();
  await pickProject(page, name);
  return name;
}

/**
 * On the Projects page, chooses a project in the list and waits for its panel. Below 900px the
 * list shows first and the panel takes its place.
 */
export async function pickProject(page: Page, name: string): Promise<void> {
  await page.getByRole('navigation', { name: 'Projects' }).getByRole('button', { name: new RegExp(`^${escapeRegExp(name)}`) }).click();
  await expect(page.getByRole('heading', { level: 2, name, exact: true })).toBeVisible();
}

/**
 * A link of step 3's tree in the rail, by its group and name: a group's heading may go on with its language
 * (`Source · es`), a link's name with its count (`Documents 3`, `Terms & translations 1/2`).
 */
export const area = (page: Page, group: 'Source' | 'Target' | 'Termbase', name: string) =>
  page.getByRole('navigation', { name: 'Main navigation' })
    .getByRole('group', { name: new RegExp(`^${group}( ·|$)`) })
    .getByRole('link', { name: new RegExp(`^${name}( \\d|$)`) });

const GROUP = { source: 'Source', target: 'Target' } as const;

/**
 * Opens a side's *Analysis* in step 3's tree (opening step 3 first when another step is shown): it shows the tool last
 * used on that side, so open a tool by name with `openScreen(page, tool, side)`.
 */
export async function chooseSide(page: Page, side: Side): Promise<void> {
  const analysis = area(page, GROUP[side], 'Analysis');
  if (!(await analysis.isVisible())) await railStep(page, 'Terminology').click();
  await analysis.click();
  await expect(page).toHaveURL(new RegExp(`side=${side}`));
}

/**
 * Starts a fresh Spanish → Italian project (named after `prefix`, made unique) and opens the documents of `side`
 * (Source by default: step 2; Target: step 3). Returns the project's name.
 */
export async function startProject(page: Page, prefix: string, side: Side = 'source'): Promise<string> {
  const name = await newProject(page, prefix);
  // A side card opens that side's documents, whether or not the project is current yet.
  const card = side === 'source' ? /^Source · .*to translate/ : /^Target · .*reference document/;
  await page.getByRole('button', { name: card }).click();
  // Step 2's documents are named Sources; step 3's Target documents, Documents.
  await expect(page.getByRole('heading', { level: 1, name: side === 'source' ? 'Sources' : 'Documents' })).toBeVisible();
  await expect(page.getByRole('group', { name: 'Working in' })).toContainText(name);
  if (side === 'target') await expect(area(page, 'Target', 'Documents')).toHaveAttribute('aria-current', 'page');
  return name;
}

/**
 * A step of the rail by its label: its name may go on with "done" (a finished step) or step 3's progress
 * ("3 of 5 settled").
 */
export const railStep = (page: Page, step: string) =>
  page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: new RegExp(`^${step}( |$)`) });

// Display names are English UI strings: call openScreen while the interface is in English.
const STEP_OF: Record<string, string> = {
  Overview: 'Project',
  Sources: 'Texts',
  Documents: 'Terminology',
  Concordance: 'Terminology',
  Collocations: 'Terminology',
  'N-grams': 'Terminology',
  'Frequency list': 'Terminology',
  'Dispersion plot': 'Terminology',
  Keyness: 'Terminology',
  'Word cloud': 'Terminology',
  'Related terms': 'Terminology',
  Equivalents: 'Terminology',
  'Segment lookup': 'Terminology',
  'Target terms': 'Terminology',
  'Terms & translations': 'Terminology',
  Validate: 'Validate',
  'Check text': 'Validate',
  Languages: 'Settings',
  Projects: 'Settings',
  'Backup and Trash': 'Settings',
};

/** Single-screen steps have no tab strip. */
const SINGLE = new Set(['Project', 'Texts']);

/** Step 3's areas that are one screen each; any other screen of step 3 is a tool of a side's *Analysis*. */
const AREAS: Record<string, ['Target' | 'Termbase', string]> = {
  Documents: ['Target', 'Documents'],
  'Target terms': ['Target', 'Terms'],
  'Terms & translations': ['Termbase', 'Terms & translations'],
};

/** Clicks a screen's tab in the step's tab strip (through More when folded). */
async function openTab(page: Page, name: string): Promise<void> {
  const strip = page.getByRole('group', { name: 'Section screens' });
  await expect(strip).toBeVisible();
  const tab = strip.getByRole('link', { name, exact: true });
  const more = strip.getByRole('button', { name: 'More' });
  // The strip measures itself after it renders, and right after a change of step it may still show the previous
  // step's More for a moment: retry until the tab itself is visible, opening More only when it is really there.
  await expect(async () => {
    if (await tab.isVisible()) return;
    await more.click({ timeout: 1_000 });
    await expect(tab).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 10_000 });
  await tab.click();
}

/**
 * Opens a screen by its display name: the rail step first, then its tab, or in step 3 its link in the tree (`side` says
 * which *Analysis* a tool is opened in).
 */
export async function openScreen(page: Page, name: string, side: Side = 'source'): Promise<void> {
  const step = STEP_OF[name];
  if (!step) throw new Error(`Unknown screen: ${name}`);
  // Settings is an icon in the header, not a step of the rail.
  if (step === 'Settings') await page.getByRole('link', { name: 'Settings', exact: true }).click();
  else await railStep(page, step).click();
  if (step === 'Terminology') {
    if (AREAS[name]) {
      await area(page, ...AREAS[name]).click();
    } else {
      // Wait for the tree. A tool of an open branch is clicked directly: below 900px, choosing that branch's
      // *Analysis* again would close the rail.
      await expect(area(page, GROUP[side], 'Analysis')).toBeVisible();
      const tool = area(page, GROUP[side], name);
      if (!(await tool.isVisible())) await chooseSide(page, side);
      await tool.click();
    }
  } else if (!SINGLE.has(step)) {
    await openTab(page, name);
  }
  // The route changes after the click: wait for it, or the next step may act on the screen being left.
  await expect(page.getByRole('heading', { level: 1, name, exact: true })).toBeVisible();
}

const LANG_BUTTON = { EN: 'English', ES: 'Español', IT: 'Italiano' } as const;

/** Switches the interface language through the header Menu. */
export async function setInterfaceLanguage(page: Page, code: 'EN' | 'ES' | 'IT'): Promise<void> {
  const menu = page.getByRole('button', { name: /^(Menu|Menú|Menù)$/ });
  await menu.click();
  await page.getByRole('button', { name: LANG_BUTTON[code], exact: true }).click();
  await page.keyboard.press('Escape');
}

/** Opens the add page from Sources and returns once its tabs are shown. */
async function openAddPage(page: Page): Promise<void> {
  await page.getByRole('link', { name: '+ Add documents' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Add documents' })).toBeVisible();
}

/**
 * From Sources, adds one file through Add documents > Upload files and waits for the list to
 * show a row for its title (the file name without the extension).
 */
export async function addDocuments(page: Page, file: string): Promise<void> {
  await openAddPage(page);
  const tab = page.getByRole('tab', { name: 'Upload files' });
  if ((await tab.getAttribute('aria-selected')) !== 'true') await tab.click();
  await expect(tab).toHaveAttribute('aria-selected', 'true');
  await page.getByLabel('Documents to upload').setInputFiles(file);
  await page.getByRole('button', { name: 'Upload', exact: true }).click();
  const title = basename(file, extname(file));
  await expect(page.getByRole('row', { name: new RegExp(escapeRegExp(title)) })).toBeVisible();
}

/**
 * From Sources, adds a pasted text through Add documents > Paste text. Waits for the list to
 * show `row` (a pattern for the new document's row) when given.
 */
export async function pasteText(page: Page, text: string, opts: { title?: string; row?: RegExp; timeout?: number } = {}): Promise<void> {
  await openAddPage(page);
  await page.getByRole('tab', { name: 'Paste text' }).click();
  if (opts.title) await page.getByLabel('Title of the pasted text').fill(opts.title);
  await page.getByLabel('Pasted text', { exact: true }).fill(text);
  await page.getByRole('button', { name: 'Add text' }).click();
  if (opts.row) await expect(page.getByRole('row', { name: opts.row }).first()).toBeVisible({ timeout: opts.timeout });
}

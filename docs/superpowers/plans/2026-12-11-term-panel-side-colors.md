# Term Panel Side Colors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show which side (Source or Target) each part of the two Termbase panels belongs to.

**Architecture:** A small `SideBlock` component draws a 3px colored top edge and a "Side · Language" label around its content. `ConceptPanel` and `TranslationView` wrap their parts in it. Teal text that belongs to the Target turns coral.

**Tech Stack:** Svelte 5, TypeScript, Vitest with Testing Library, Playwright. Run commands from `frontend/`.

**Spec:** `docs/superpowers/specs/2026-12-11-term-panel-side-colors-design.md`

## Global Constraints

- Source uses `--accent`, Target uses `--area-target`; the edge is 3px.
- Color is never the only signal: the text label says the side.
- No new colors, no new translation keys (`side.source`, `side.target` exist), no behaviour changes.
- Status and domain colors, highlights, buttons, form controls, focus rings and the left lists stay as they are.
- Readable in light and dark; works in the narrow (stacked) layout.

## Review Focus

- Language names arrive after the panel is drawn: the label must update from the code (`it`) to the name (`Italian`). Test in Task 2.
- A row without a concept (negative id, no add box or synonyms): both sections still appear. Test in Task 1.
- "Also translates" names are Source terms inside the Target section: they stay teal. Test in Task 1.

---

### Task 1: `SideBlock` and the concept panel

**Files:**
- Create: `frontend/src/lib/ui/SideBlock.svelte`
- Modify: `frontend/src/lib/ui/ConceptPanel.svelte`, `ConceptTranslations.svelte`, `TranslationLines.svelte`
- Modify: `docs/termbase.md` ("### The panel"), `docs/accessibility.md` (generated)
- Test: `frontend/tests/ConceptPanel.test.ts`, `frontend/tests/contrast.test.ts`

**Interfaces:**
- Produces: `SideBlock.svelte` with props `{ side: Side; lang: string; children: Snippet }` (`Side` from `../types`, `lang` is a language code).

`SideBlock` renders `<div class="block" role="group" aria-labelledby={labelId} data-side={side}>`, then the label `{t('side.' + side)} · {languageName(lang)}`, then the children. It is a `div`, not a `section`: existing unit and e2e tests find the panel as the heading's closest `section`. The label is not a heading. Content is a flex column with `gap: var(--s-3)`.

- [ ] **Step 1: Write the failing tests**

In `ConceptPanel.test.ts`, using the file's `mount`, `panel`, `box` helpers:

```ts
const side = (name: 'Source' | 'Target') => within(panel()).getByRole('group', { name: new RegExp(`^${name} · `) });

describe('the concept panel: sides', () => {
  it('puts the term in the Source section, the translations in the Target one, and entry actions in neither', async () => {
    await mount(11);
    const [source, target] = [side('Source'), side('Target')];
    expect(within(source).getByRole('heading', { level: 2 })).toHaveTextContent('seguro');
    expect(within(source).getByRole('button', { name: '+ Add synonym' })).toBeInTheDocument();
    expect(within(target).getByRole('table')).toBeInTheDocument();
    expect(target.querySelector('input, select, button')).toBe(box()); // the add box comes first
    for (const name of ['Edit details', 'Delete', 'Close']) {
      const button = within(panel()).getByRole('button', { name });
      expect(button.closest('[role="group"]')).toBeNull();
    }
  });

  it('keeps both sections for a row without a concept', async () => {
    rows = [row(3, null, 'seguro', 'protezione')];
    await mount(-3);
    expect(side('Source')).toHaveTextContent('seguro');
    expect(side('Target')).toHaveTextContent('protezione');
    expect(screen.queryByRole('textbox', { name: 'Add a translation' })).toBeNull();
  });
});
```

In `contrast.test.ts`: add the pair `['--area-target', '--panel', 'area-target on panel']` after `'accent on panel'`, import the sources, and add:

```ts
import translationsSrc from '../src/lib/ui/ConceptTranslations.svelte?raw';
import linesSrc from '../src/lib/ui/TranslationLines.svelte?raw';
import sideSrc from '../src/lib/ui/SideBlock.svelte?raw';

describe('side colours in the term panel', () => {
  it('the block edge and label take the colour of the side', () => {
    expect(sideSrc).toMatch(/\[data-side='source'\][^{]*\{[^}]*var\(--accent\)/);
    expect(sideSrc).toMatch(/\[data-side='target'\][^{]*\{[^}]*var\(--area-target\)/);
    expect(sideSrc).toMatch(/border-top:\s*3px solid/);
  });
  it('Target things are coral; the names of other source terms stay teal', () => {
    expect(translationsSrc).toMatch(/\.cname\s*\{[^}]*color:\s*var\(--area-target\)/);
    expect(translationsSrc).toMatch(/\.sbar > span\s*\{[^}]*background:\s*var\(--area-target\)/);
    expect(translationsSrc).toMatch(/\.also\s*\{[^}]*color:\s*var\(--accent\)/);
    expect(linesSrc).toMatch(/\.more\s*\{[^}]*color:\s*var\(--area-target\)/);
  });
});
```

`.also` must stay declared after `.cname` so its colour wins.

- [ ] **Step 2: Run the tests to see them fail**

Run: `npx vitest run ConceptPanel contrast`
Expected: FAIL (`SideBlock.svelte` does not exist; no element with role `group`).

- [ ] **Step 3: Create `SideBlock.svelte` and apply it in `ConceptPanel.svelte`**

Panel order, top to bottom:
1. Neutral top row (wraps): the `.meta` note (origin, date) on the left; Edit details, Delete, Close on the right.
2. `<SideBlock side="source" lang={project.src_lang}>`: `h2`, grammar, hits, example, `SynonymBar` (still only when `editable`).
3. `<SideBlock side="target" lang={project.tgt_lang}>`: `ConceptTranslations`.

- [ ] **Step 4: Apply the color changes** in `ConceptTranslations.svelte` and `TranslationLines.svelte`, as the tests state them.

- [ ] **Step 5: Update the docs**

In `docs/termbase.md` under "### The panel", replace the **Header**, ***Edit details*** and ***Synonyms*** bullets with: the top row (origin, last change, *Edit details*, *Delete*, *Close*), the teal **Source** section (what the Header bullet listed, plus *Synonyms*), and the coral **Target** section (the add box, translations table and lines). Keep the existing links and wording about what the buttons do.

Run: `UPDATE_DOCS=1 npx vitest run contrast` (adds the new pair to `docs/accessibility.md`).

- [ ] **Step 6: Run the tests**

Run: `npx vitest run ConceptPanel contrast Termbase SynonymBar tokensUsed`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add frontend/src frontend/tests docs/termbase.md docs/accessibility.md
git commit -m "Termbase: mark the Source and Target parts of the term panel"
```

### Task 2: The by-translation panel

**Files:**
- Modify: `frontend/src/lib/ui/TranslationView.svelte`
- Modify: `docs/termbase.md` (the "**By translation**" paragraph)
- Test: `frontend/tests/TranslationView.test.ts`

**Interfaces:**
- Consumes: `SideBlock.svelte`, props `{ side: Side; lang: string; children: Snippet }`.

- [ ] **Step 1: Write the failing test**

Using the file's `mountView` and `openPanel`; import `ensureLanguageName` from `../src/lib/context.svelte`.

```ts
it('marks the panel Target, Source, Target, and names the languages once known', async () => {
  await mountView();
  await openPanel();
  const groups = () => screen.getAllByRole('group', { name: /^(Source|Target) · / });
  expect(groups().map((g) => g.dataset.side)).toEqual(['target', 'source', 'target']);
  expect(within(groups()[0]).getByRole('heading', { level: 2 })).toHaveTextContent(/protezione/i);
  expect(within(groups()[1]).getByRole('table')).toBeInTheDocument();
  await ensureLanguageName();
  await waitFor(() => expect(screen.getAllByRole('group', { name: 'Target · Italian' })).toHaveLength(2));
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run TranslationView`
Expected: FAIL, no elements with role `group`.

- [ ] **Step 3: Wrap the three parts in `TranslationView.svelte`**

`target`: the `header` (Close stays beside the heading). `source`: the `.scroll` table (its `.link` stays teal). `target`: `TranslationLines`. Order unchanged.

- [ ] **Step 4: Update the "By translation" paragraph** in `docs/termbase.md`: say that the opened panel marks its hits as Target, the concept lines as Source, and the concordance lines as Target.

- [ ] **Step 5: Run everything**

Run, each expected to pass with no errors:
- `npm test`
- `npm run check`
- `npm run lint`
- `npm run e2e`

- [ ] **Step 6: Look at it**

Open both panels in the running app, in light and dark, and at a width below 900 px. Check that the sections are easy to tell apart and nothing overflows. Send screenshots to the user.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/lib/ui/TranslationView.svelte frontend/tests/TranslationView.test.ts docs/termbase.md
git commit -m "Termbase: mark the sides of the by-translation panel"
```

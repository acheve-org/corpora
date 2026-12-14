import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Projects from '../src/screens/Projects.svelte';
import { corpusStore } from '../src/lib/corpus.svelte';
import { loadLanguageNames } from '../src/lib/context.svelte';
import { messages } from '../src/lib/messages.svelte';
import { projectStore } from '../src/lib/projects.svelte';
import { go, route } from '../src/lib/router.svelte';
import { __setViewportForTests } from '../src/lib/viewport.svelte';
import { setLang } from '../src/lib/i18n';
import type { Corpus, Project } from '../src/lib/types';
import { project } from './fixtures';

const side = (id: number, project_id: number, role: 'source' | 'target', lang: string): Corpus => ({
  id,
  name: `p${project_id} · ${role}`,
  lang,
  project_id,
  is_reference: 0,
  role,
  docs: 0,
  tokens: 0,
});

interface Call {
  method: string;
  path: string;
  body?: Record<string, unknown>;
}
let calls: Call[];
let projects: Project[];
let corpora: Corpus[];
let languages: Record<string, string>;

const res = (status: number, body: unknown) => ({ ok: status < 400, status, statusText: 'x', json: async () => body });

beforeEach(async () => {
  calls = [];
  languages = { es: 'Spanish', it: 'Italian', en: 'English' };
  projects = [
    project({
      id: 7,
      name: 'Acme',
      notes: 'Client prefers formal tone.',
      source_corpus_id: 1,
      target_corpus_id: 2,
      source_docs: 12,
      source_tokens: 4001,
      target_docs: 1,
      target_tokens: 60000,
      terms: 9,
      terms_approved: 5,
      terms_candidate: 4,
    }),
    project({ id: 8, name: 'Bolt', src_lang: 'en', tgt_lang: 'es', source_corpus_id: 3, target_corpus_id: 4 }),
  ];
  corpora = [
    side(1, 7, 'source', 'es'),
    side(2, 7, 'target', 'it'),
    side(3, 8, 'source', 'en'),
    side(4, 8, 'target', 'es'),
  ];
  corpusStore.list = [...corpora];
  corpusStore.currentId = 1;
  corpusStore.loaded = true;
  projectStore.list = [];
  messages.clear();
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      const path = new URL(url, 'http://x').pathname;
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path, body });
      if (path === '/api/languages') return res(200, languages);
      if (path === '/api/projects' && method === 'GET') return res(200, projects);
      if (path === '/api/projects' && method === 'POST') {
        projects = [
          ...projects,
          project({
            id: 11,
            name: body.name,
            src_lang: body.src_lang,
            tgt_lang: body.tgt_lang,
            source_corpus_id: 21,
            target_corpus_id: 22,
          }),
        ];
        corpora = [...corpora, side(21, 11, 'source', body.src_lang), side(22, 11, 'target', body.tgt_lang)];
        return res(201, { id: 11, source_corpus_id: 21, target_corpus_id: 22 });
      }
      if (path === '/api/corpora' && method === 'GET') return res(200, corpora);
      if (/^\/api\/projects\/\d+$/.test(path) && method === 'DELETE') {
        const id = Number(path.split('/').pop());
        projects = projects.filter((p) => p.id !== id);
        corpora = corpora.filter((c) => c.project_id !== id);
        return res(204, null);
      }
      if (/^\/api\/projects\/\d+$/.test(path) && method === 'PATCH') {
        const id = Number(path.split('/').pop());
        projects = projects.map((p) => (p.id === id ? { ...p, ...body } : p));
        return res(200, {});
      }
      if (/\/parallel$/.test(path)) return res(200, { documents: 0, segments: 0, partners: [] });
      return res(404, { detail: 'nope' });
    }),
  );
  await loadLanguageNames();
});

afterEach(() => {
  __setViewportForTests({ stacked: false });
  setLang('en');
  go('sources', { side: 'source' }); // explicit: go() keeps the side of a sided screen it stays on
  vi.unstubAllGlobals();
  corpusStore.list = [];
  corpusStore.currentId = null;
  projectStore.list = [];
});

async function show() {
  render(Projects);
  await waitFor(() => expect(projectStore.list).toHaveLength(projects.length));
  await tick();
}
const openProjectMenu = async () => {
  await fireEvent.click(screen.getByRole('button', { name: 'Project actions' }));
  await tick();
  return screen.getByRole('menu', { name: 'Project actions' });
};
const askDeleteProject = async () => {
  await fireEvent.click(within(await openProjectMenu()).getByRole('menuitem', { name: 'Delete project…' }));
  await tick();
};
const openNewProject = async () => {
  await fireEvent.click(screen.getByRole('button', { name: 'New project' }));
  await tick();
  const dlg = screen.getByRole('dialog', { name: 'New project' });
  await waitFor(() => expect(within(dlg).getByLabelText('Into')).toHaveValue('it'));
  return dlg;
};

describe('Projects screen first run', () => {
  it('no projects: the first-run hint, and + New opens the dialog with the first-run placeholder', async () => {
    projects = [];
    corpora = [];
    corpusStore.list = [];
    corpusStore.currentId = null;
    render(Projects);
    await waitFor(() => expect(projectStore.loaded).toBe(true));
    await tick();
    expect(screen.getByText('Start your first project')).toBeInTheDocument();
    const dlg = await openNewProject();
    expect(within(dlg).getByPlaceholderText('Contracts 2024')).toBeInTheDocument();
  });
});

describe('Projects screen opened from the first-run checklist', () => {
  it('?new=1 opens the New project dialog and drops the param from the address', async () => {
    projects = [];
    corpora = [];
    corpusStore.list = [];
    corpusStore.currentId = null;
    go('projects', { new: '1' });
    render(Projects);
    await tick();
    expect(screen.getByRole('dialog', { name: 'New project' })).toBeInTheDocument();
    expect(route.params).toEqual({});
    expect(location.hash).toBe('#/projects');
  });

  it('without the param no dialog opens', async () => {
    go('projects');
    await show();
    expect(screen.queryByRole('dialog', { name: 'New project' })).toBeNull();
  });
});

describe('Projects screen list', () => {
  it('is a navigation landmark listing each project with its pair; the working project is chosen', async () => {
    await show();
    const nav = screen.getByRole('navigation', { name: 'Projects' });
    const acme = within(nav).getByRole('button', { name: /^Acme/ });
    expect(acme).toHaveAttribute('aria-pressed', 'true');
    expect(acme).toHaveTextContent('es → it');
    const bolt = within(nav).getByRole('button', { name: /^Bolt/ });
    expect(bolt).toHaveAttribute('aria-pressed', 'false');
    expect(bolt).toHaveTextContent('en → es');
    expect(within(nav).queryByRole('button', { name: /No project/ })).toBeNull();
  });

  it('follows the working project when it is on the target side', async () => {
    corpusStore.currentId = 4;
    await show();
    expect(screen.getByRole('button', { name: /^Bolt/ })).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('Projects screen new project dialog', () => {
  it('lists the installed languages for Translate from and Into, with the fixed-pair note', async () => {
    await show();
    const dlg = await openNewProject();
    const names = (label: string) =>
      within(within(dlg).getByLabelText(label))
        .getAllByRole('option')
        .map((o) => o.textContent);
    expect(names('Translate from')).toEqual(['Spanish', 'Italian', 'English']);
    expect(names('Into')).toEqual(['Spanish', 'Italian', 'English']);
    expect(within(dlg).getByLabelText('Translate from')).toHaveValue('es');
    expect(
      within(dlg).getByText('Only installed languages are listed. The pair is fixed once the project exists.'),
    ).toBeInTheDocument();
    expect(within(dlg).getByRole('textbox', { name: 'Name' })).toHaveAttribute('maxlength', '120');
    expect(within(dlg).getByRole('button', { name: 'Create project' })).toBeDisabled();
  });

  it('refuses the same language twice, inline, and sends nothing', async () => {
    await show();
    const dlg = await openNewProject();
    await fireEvent.input(within(dlg).getByRole('textbox', { name: 'Name' }), { target: { value: 'Zed' } });
    await fireEvent.change(within(dlg).getByLabelText('Into'), { target: { value: 'es' } });
    await tick();
    expect(within(dlg).getByRole('alert')).toHaveTextContent('Choose two different languages.');
    const create = within(dlg).getByRole('button', { name: 'Create project' });
    expect(create).toBeDisabled();
    await fireEvent.submit(dlg.querySelector('form')!);
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('posts the name and the pair, then opens step 1 on the new project source side', async () => {
    go('projects');
    await show();
    const dlg = await openNewProject();
    expect(within(dlg).queryByRole('alert')).toBeNull();
    await fireEvent.input(within(dlg).getByRole('textbox', { name: 'Name' }), { target: { value: ' Zed ' } });
    await fireEvent.change(within(dlg).getByLabelText('Translate from'), { target: { value: 'en' } });
    await fireEvent.click(within(dlg).getByRole('button', { name: 'Create project' }));
    await waitFor(() => expect(corpusStore.currentId).toBe(21));
    expect(calls.find((c) => c.method === 'POST' && c.path === '/api/projects')?.body).toEqual({
      name: 'Zed',
      notes: '',
      src_lang: 'en',
      tgt_lang: 'it',
    });
    expect(messages.current).toEqual({ text: 'Project created.', kind: 'ok' });
    await waitFor(() => expect(route.screen).toBe('sources'));
    expect(route.params).toEqual({ side: 'source' });
    expect(screen.queryByRole('dialog', { name: 'New project' })).toBeNull();
  });

  it('shows the server error and keeps the dialog open', async () => {
    await show();
    const dlg = await openNewProject();
    vi.mocked(fetch).mockImplementationOnce(
      async () => res(409, { detail: 'A project with this name already exists' }) as never,
    );
    await fireEvent.input(within(dlg).getByRole('textbox', { name: 'Name' }), { target: { value: 'Acme' } });
    await fireEvent.click(within(dlg).getByRole('button', { name: 'Create project' }));
    await waitFor(() => expect(messages.current?.kind).toBe('err'));
    expect(screen.getByRole('dialog', { name: 'New project' })).toBeInTheDocument();
  });
});

describe('Projects screen panel', () => {
  it('shows the name with ✎, Current, the ⋯ menu and no corpus table, New corpus or Corpus settings', async () => {
    await show();
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(/^Acme$/);
    expect(screen.getByRole('button', { name: 'Rename project' })).toBeInTheDocument();
    expect(screen.getByText('Current')).toBeInTheDocument();
    const menu = await openProjectMenu();
    expect(
      within(menu)
        .getAllByRole('menuitem')
        .map((i) => i.textContent?.trim()),
    ).toEqual(['Delete project…']);
    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.queryByRole('button', { name: 'New corpus' })).toBeNull();
    expect(screen.queryByText('Corpus settings')).toBeNull();
  });

  it('shows the Source, Target and Termbase cards with the project counts', async () => {
    await show();
    const source = screen.getByRole('button', { name: /^Source · Spanish/ });
    expect(source).toHaveTextContent('12 texts to translate');
    expect(source).toHaveTextContent('4,001 words');
    const target = screen.getByRole('button', { name: /^Target · Italian/ });
    expect(target).toHaveTextContent('1 reference document');
    expect(target).toHaveTextContent('60,000 words');
    expect(target).toHaveTextContent('workable');
    const termbase = screen.getByRole('region', { name: 'Termbase' });
    expect(termbase).toHaveTextContent('9 entries');
    expect(termbase).toHaveTextContent('5 approved');
    expect(termbase).toHaveTextContent('4 candidates');
  });

  it('clicking the Target card works on the target side and opens Sources', async () => {
    go('projects');
    await show();
    await fireEvent.click(screen.getByRole('button', { name: /^Target · Italian/ }));
    await waitFor(() => expect(corpusStore.currentId).toBe(2));
    expect(route.screen).toBe('sources');
  });

  it('another project shows Open, which works on its source side', async () => {
    await show();
    await fireEvent.click(screen.getByRole('button', { name: /^Bolt/ }));
    await tick();
    expect(screen.queryByText('Current')).toBeNull();
    await fireEvent.click(screen.getByRole('button', { name: 'Open Bolt' }));
    await waitFor(() => expect(corpusStore.currentId).toBe(3));
    expect(screen.getByText('Current')).toBeInTheDocument();
  });

  it('shows the notes and saves a change on blur', async () => {
    await show();
    const notes = screen.getByRole('textbox', { name: 'Notes' });
    expect(notes).toHaveValue('Client prefers formal tone.');
    await fireEvent.input(notes, { target: { value: 'Formal tone.' } });
    await fireEvent.blur(notes);
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PATCH' && c.path === '/api/projects/7')?.body).toEqual({
        notes: 'Formal tone.',
      }),
    );
    expect(messages.current).toEqual({ text: 'Notes saved.', kind: 'ok' });
  });

  it('leaves the cards usable while the notes are being saved', async () => {
    await show();
    const answer = fetch;
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string, init?: RequestInit) =>
        init?.method === 'PATCH' ? new Promise<never>(() => {}) : answer(url, init),
      ),
    );
    const notes = screen.getByRole('textbox', { name: 'Notes' });
    await fireEvent.input(notes, { target: { value: 'Formal tone.' } });
    await fireEvent.blur(notes);
    await tick();
    expect(screen.getByRole('button', { name: /^Source · / })).toBeEnabled();
    expect(screen.getByRole('button', { name: /^Target · / })).toBeEnabled();
  });

  it('unchanged notes send nothing on blur', async () => {
    await show();
    await fireEvent.blur(screen.getByRole('textbox', { name: 'Notes' }));
    await tick();
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('✎ swaps the heading for an input; Enter renames the project with PATCH', async () => {
    await show();
    await fireEvent.click(screen.getByRole('button', { name: 'Rename project' }));
    await tick();
    expect(screen.queryByRole('heading', { level: 2 })).toBeNull();
    const input = screen.getByLabelText('Name of project Acme');
    expect(input).toHaveFocus();
    expect(input).toHaveValue('Acme');
    await fireEvent.input(input, { target: { value: ' Acme 2 ' } });
    await fireEvent.keyDown(input, { key: 'Enter' });
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PATCH' && c.path === '/api/projects/7')?.body).toEqual({ name: 'Acme 2' }),
    );
    expect(messages.current).toEqual({ text: 'Project renamed.', kind: 'ok' });
    await waitFor(() => expect(screen.getByRole('button', { name: 'Rename project' })).toHaveFocus());
  });

  it('Escape cancels the rename and sends nothing', async () => {
    await show();
    await fireEvent.click(screen.getByRole('button', { name: 'Rename project' }));
    await tick();
    const input = screen.getByLabelText('Name of project Acme');
    await fireEvent.input(input, { target: { value: 'Draft' } });
    await fireEvent.keyDown(input, { key: 'Escape' });
    await tick();
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(/^Acme$/);
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });
});

describe('Projects screen delete', () => {
  it('Delete project… confirms that the project goes to the Trash, then DELETEs and reloads', async () => {
    await show();
    await fireEvent.click(screen.getByRole('button', { name: /^Bolt/ }));
    await askDeleteProject();
    const dlg = screen.getByRole('dialog', { name: 'Delete this project?' });
    expect(dlg).toHaveTextContent('Move project “Bolt” to the Trash');
    expect(dlg).not.toHaveTextContent('Move corpora');
    expect(within(dlg).queryByRole('combobox')).toBeNull();
    await fireEvent.click(within(dlg).getByRole('button', { name: 'Move to Trash' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/projects/8')).toBe(true));
    expect(messages.current).toEqual({ text: 'Project moved to the Trash.', kind: 'ok' });
    await waitFor(() => expect(screen.queryByRole('button', { name: /^Bolt/ })).toBeNull());
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(/^Acme$/);
  });

  it('Cancel sends nothing', async () => {
    await show();
    await askDeleteProject();
    await fireEvent.click(
      within(screen.getByRole('dialog', { name: 'Delete this project?' })).getByRole('button', { name: 'Cancel' }),
    );
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);
  });

  it('deleting the working project moves the working side to another project', async () => {
    await show();
    await askDeleteProject();
    await fireEvent.click(
      within(screen.getByRole('dialog', { name: 'Delete this project?' })).getByRole('button', {
        name: 'Move to Trash',
      }),
    );
    await waitFor(() => expect(corpusStore.currentId).toBe(3));
  });
});

describe('Projects screen stacked below 900px', () => {
  beforeEach(() => __setViewportForTests({ stacked: true }));

  it('arriving shows the list only; choosing a project shows its panel and Back', async () => {
    await show();
    expect(screen.queryByRole('button', { name: 'Back' })).toBeNull();
    await fireEvent.click(screen.getByRole('button', { name: /^Bolt/ }));
    await tick();
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(/^Bolt$/);
    expect(screen.getByRole('button', { name: 'Back' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Projects' })).toBeNull();
  });

  it('Back shows the list and focuses the chosen project', async () => {
    await show();
    await fireEvent.click(screen.getByRole('button', { name: /^Bolt/ }));
    await tick();
    await fireEvent.click(screen.getByRole('button', { name: 'Back' }));
    await tick();
    const bolt = screen.getByRole('button', { name: /^Bolt/ });
    await waitFor(() => expect(document.activeElement).toBe(bolt));
  });

  it('deleting the shown project goes back to the list, focused on the project now chosen', async () => {
    await show();
    await fireEvent.click(screen.getByRole('button', { name: /^Bolt/ }));
    await tick();
    await askDeleteProject();
    await fireEvent.click(
      within(screen.getByRole('dialog', { name: 'Delete this project?' })).getByRole('button', {
        name: 'Move to Trash',
      }),
    );
    await waitFor(() => expect(screen.getByRole('navigation', { name: 'Projects' })).toBeInTheDocument());
    const acme = screen.getByRole('button', { name: /^Acme/ });
    await waitFor(() => expect(acme).toHaveFocus());
  });
});

import { fireEvent, render, screen } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import HeaderActions from '../src/lib/ui/HeaderActions.svelte';
import Rail from '../src/lib/ui/Rail.svelte';
import { catalogues, fmt, fmtDateTime, LANGS, setLang, t, type Lang } from '../src/lib/i18n';
import { en } from '../src/lib/locales/en';

const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

// Every catalogue added besides English is held to these.
const others = Object.entries(catalogues).filter(([code]) => code !== 'en');

describe('catalogues', () => {
  it('there is one for every interface language', () => {
    expect(Object.keys(catalogues).sort()).toEqual([...LANGS].sort());
  });

  it('each has the keys and placeholders of the English one, and no empty strings', () => {
    for (const [code, m] of others) {
      expect(Object.keys(m).sort(), code).toEqual(Object.keys(en).sort());
      for (const k of Object.keys(en)) {
        expect(placeholders(m[k]), `${code} ${k}`).toEqual(placeholders(en[k]));
        if (en[k].trim()) expect(m[k].trim(), `${code} ${k}`).not.toBe('');
      }
    }
  });
});

// The app has English only, but stays ready for more: a made-up second language proves the switch still works.
describe('language switch', () => {
  const extra = 'xx' as Lang;
  beforeEach(() => {
    localStorage.clear();
    catalogues[extra] = { 'nav.step.texts': 'Xx texts' };
    setLang('en');
  });
  afterEach(() => {
    delete (catalogues as Partial<typeof catalogues>)[extra];
    setLang('en');
  });

  it('re-renders already mounted screens without remounting them', async () => {
    render(Rail);
    const link = screen.getByRole('link', { name: 'Source texts' });
    setLang(extra);
    await tick();
    expect(screen.getByRole('link', { name: 'Xx texts' })).toBe(link);
  });

  it('sets <html lang> and remembers the choice', () => {
    setLang(extra);
    expect(document.documentElement.lang).toBe(extra);
    expect(localStorage.getItem('corpora.lang')).toBe(extra);
  });

  it('falls back to English for a key a language lacks, and returns an unknown key as is', () => {
    setLang(extra);
    expect(t('nav.sources')).toBe('Sources');
    expect(t('no.such.key')).toBe('no.such.key');
  });

  it('is not offered in the header menu while there is one language', async () => {
    render(HeaderActions);
    await fireEvent.click(screen.getByRole('button', { name: 'Menu' }));
    expect(screen.getByRole('group', { name: 'Theme' })).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Language' })).toBeNull();
  });

  it('formats numbers by the conventions of the language', () => {
    expect(fmt(1234567.5)).toBe('1,234,567.5');
  });
});

describe('fmtDateTime', () => {
  const tz = process.env.TZ;
  beforeEach(() => {
    process.env.TZ = 'America/New_York';
    setLang('en');
  });
  afterEach(() => {
    process.env.TZ = tz;
    setLang('en');
  });

  it('reads a stored timestamp without an offset as UTC and shows it in local time', () => {
    expect(fmtDateTime('2026-11-29 10:05:33')).toBe('11/29/2026, 05:05 AM');
    expect(fmtDateTime('2026-11-29T10:05:33')).toBe('11/29/2026, 05:05 AM');
  });

  it('honours an explicit Z or offset', () => {
    expect(fmtDateTime('2026-11-29T10:05:33Z')).toBe('11/29/2026, 05:05 AM');
    expect(fmtDateTime('2026-11-29T10:05:33.250+02:00')).toBe('11/29/2026, 03:05 AM');
  });

  it('leaves anything else as it is', () => {
    expect(fmtDateTime('yesterday')).toBe('yesterday');
  });
});

describe('first-visit language', () => {
  async function fresh(languages: string[], stored?: string) {
    vi.resetModules();
    localStorage.clear();
    if (stored) localStorage.setItem('corpora.lang', stored);
    vi.spyOn(navigator, 'languages', 'get').mockReturnValue(languages);
    return (await import('../src/lib/locale.svelte')).locale.code;
  }
  afterEach(() => vi.restoreAllMocks());

  it('is English whatever the browser asks for, or an earlier version remembered', async () => {
    expect(await fresh(['es-ES', 'it'])).toBe('en');
    expect(await fresh(['de'], 'es')).toBe('en');
  });
});

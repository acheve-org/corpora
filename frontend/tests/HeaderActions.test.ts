import { render, screen } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, describe, expect, it } from 'vitest';
import HeaderActions from '../src/lib/ui/HeaderActions.svelte';
import { go } from '../src/lib/router.svelte';
import { setLang } from '../src/lib/i18n';

afterEach(() => {
  setLang('en');
  go('sources');
});

const settings = () => screen.getByRole('link', { name: 'Settings' });

describe('HeaderActions', () => {
  it('shows Settings then Menu, as icons with names and tooltips', () => {
    render(HeaderActions);
    const menu = screen.getByRole('button', { name: 'Menu' });
    expect(settings()).toHaveAttribute('title', 'Settings');
    expect(menu).toHaveAttribute('title', 'Menu');
    expect(settings().textContent?.trim()).toBe('');
    expect(menu.textContent?.trim()).toBe('');
    expect(settings().querySelector('svg[data-icon="settings"]')).not.toBeNull();
    expect(settings().compareDocumentPosition(menu) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('Settings is current on its screens and returns to the last one', async () => {
    go('trash');
    go('validate');
    render(HeaderActions);
    expect(settings()).toHaveAttribute('href', '#/trash');
    expect(settings()).not.toHaveAttribute('aria-current');
    go('trash');
    await tick();
    expect(settings()).toHaveAttribute('aria-current', 'page');
  });

  it('names both in the interface language', async () => {
    render(HeaderActions);
    setLang('es');
    await tick();
    expect(screen.getByRole('link', { name: 'Ajustes' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Menú' })).toBeInTheDocument();
  });
});

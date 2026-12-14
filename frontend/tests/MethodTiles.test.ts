import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import MethodTiles from '../src/lib/ui/add/MethodTiles.svelte';

describe('MethodTiles', () => {
  it('links the three methods to the add page; Aligned texts is hidden', () => {
    render(MethodTiles);
    const hrefs = screen.getAllByRole('link').map((a) => a.getAttribute('href'));
    expect(hrefs).toEqual([
      '#/sources/add?m=web&side=source',
      '#/sources/add?m=up&side=source',
      '#/sources/add?m=paste&side=source',
    ]);
  });

  it('names each method and describes it', () => {
    render(MethodTiles);
    for (const name of ['From the web', 'Upload files', 'Paste text']) {
      expect(screen.getByRole('link', { name: new RegExp(name) })).toBeInTheDocument();
    }
    expect(screen.getByText('A page, a list of addresses, or an index page')).toBeInTheDocument();
    expect(screen.getByText('DOCX, PDF, XLSX/CSV, XLIFF, SRT, TXT…')).toBeInTheDocument();
  });
});

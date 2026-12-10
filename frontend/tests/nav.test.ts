import { describe, expect, it } from 'vitest';
import { SCREENS } from '../src/lib/router.svelte';
import {
  ANALYSIS_TOOLS, AREA_GROUPS, BACK_LINKS, SCOPE_SCREENS, SHARED_TOOLS, SIDED_SCREENS, SOURCE_TOOLS, STEPS, TARGET_TOOLS,
  analysisTools, areaOf, fitTabs, stepOf, stepTabs, toolOnSide,
} from '../src/lib/nav';

describe('nav model', () => {
  it('SCOPE_SCREENS lists the screens the document filter applies to', () => {
    expect([...SCOPE_SCREENS]).toEqual([
      'concordance', 'collocations', 'ngrams', 'frequency', 'dispersion', 'keyness', 'cloud', 'related',
      'equivalents', 'lookup',
    ]);
    for (const s of SCOPE_SCREENS) expect(SCREENS).toContain(s);
  });

  it('the steps are Project, Texts, Termbase, Validate and Settings, numbered 1 to 4', () => {
    expect(STEPS.map((s) => s.id)).toEqual(['project', 'texts', 'termbase', 'validate', 'settings']);
    expect(STEPS.map((s) => s.n)).toEqual([1, 2, 3, 4, undefined]);
    expect(STEPS.filter((s) => s.bottom).map((s) => s.id)).toEqual(['settings']);
  });

  it('every screen belongs to a step', () => {
    for (const s of SCREENS) {
      expect(STEPS.map((x) => x.id)).toContain(stepOf(s, 'source'));
      expect(STEPS.map((x) => x.id)).toContain(stepOf(s, 'target'));
    }
  });

  it('stepOf maps screens to steps, by side', () => {
    expect(stepOf('sources', 'source')).toBe('texts');
    expect(stepOf('sources', null)).toBe('texts');
    expect(stepOf('sources-add', 'source')).toBe('texts');
    expect(stepOf('sources', 'target')).toBe('termbase');
    expect(stepOf('sources-read', 'target')).toBe('termbase');
    expect(stepOf('candidates', 'source')).toBe('termbase');
    expect(stepOf('keyness', 'target')).toBe('termbase');
    expect(stepOf('translations', null)).toBe('termbase');
    expect(stepOf('check', 'target')).toBe('validate');
    expect(stepOf('validate', 'source')).toBe('validate');
    expect(stepOf('overview', null)).toBe('project');
    expect(stepOf('trash', 'target')).toBe('settings');
  });

  it('stepTabs lists that side\'s tools, then the shared ones, on step 3', () => {
    expect(stepTabs('termbase', 'target', false)).toEqual([
      'sources', 'frequency', 'concordance', 'collocations', 'ngrams', 'dispersion', 'keyness', 'cloud', 'related',
      'candidates', 'termbase', 'translations',
    ]);
    expect(stepTabs('termbase', 'source', false)).toEqual([
      'frequency', 'concordance', 'collocations', 'ngrams', 'dispersion', 'keyness', 'cloud', 'related',
      'termbase', 'translations',
    ]);
  });

  it('stepTabs hides Equivalents and Segment lookup for now, even for an aligned corpus', () => {
    expect(stepTabs('termbase', 'source', true)).not.toContain('equivalents');
    expect(stepTabs('termbase', 'source', true)).not.toContain('lookup');
  });

  it('stepTabs gives the fixed lists of the other steps', () => {
    expect(stepTabs('project', 'source', false)).toEqual(['overview']);
    expect(stepTabs('texts', 'target', false)).toEqual(['sources']);
    expect(stepTabs('validate', 'source', false)).toEqual(['validate', 'check']);
    expect(stepTabs('settings', 'source', false)).toEqual(['languages', 'projects', 'trash']);
  });

  it('the tool lists and the sided screens', () => {
    expect(SHARED_TOOLS).toEqual(['termbase', 'translations']);
    expect(SOURCE_TOOLS).toContain('equivalents');
    expect(TARGET_TOOLS).toContain('lookup');
    expect(new Set(SIDED_SCREENS)).toEqual(
      new Set([...SOURCE_TOOLS, ...TARGET_TOOLS, 'sources-add', 'sources-read']),
    );
    expect(SIDED_SCREENS).not.toContain('termbase');
  });

  it('toolOnSide keeps a tool the other side has, otherwise falls back', () => {
    expect(toolOnSide('concordance', 'target')).toBe('concordance');
    expect(toolOnSide('sources', 'source')).toBe('frequency');
    expect(toolOnSide('candidates', 'source')).toBe('frequency');
    expect(toolOnSide('candidates', 'target')).toBe('candidates');
  });

  it('AREA_GROUPS lists the areas of step 3 by side, in the tree\'s order', () => {
    expect(AREA_GROUPS).toEqual([
      { id: 'source', areas: ['source-analysis'] },
      { id: 'target', areas: ['target-documents', 'target-analysis', 'target-terms'] },
      { id: 'termbase', areas: ['entries', 'translations'] },
    ]);
  });

  it('areaOf names the place in step 3', () => {
    expect(areaOf('keyness', 'source')).toBe('source-analysis');
    expect(areaOf('keyness', 'target')).toBe('target-analysis');
    expect(areaOf('sources-read', 'target')).toBe('target-documents');
    expect(areaOf('sources', 'source')).toBeNull();
    expect(areaOf('candidates', 'target')).toBe('target-terms');
    expect(areaOf('termbase', 'target')).toBe('entries');
    expect(areaOf('translations', 'source')).toBe('translations');
    expect(areaOf('validate', 'source')).toBeNull();
  });

  it('areaOf: the Source side has no terms area, and Add documents belongs to Documents', () => {
    expect(areaOf('candidates', 'source')).toBeNull();
    expect(areaOf('sources-add', 'target')).toBe('target-documents');
  });

  it('analysisTools lists the tools of an analysis area, hidden ones left out', () => {
    expect(ANALYSIS_TOOLS).not.toContain('candidates');
    expect(ANALYSIS_TOOLS).toContain('equivalents');
    const shown = [
      'frequency', 'concordance', 'collocations', 'ngrams', 'dispersion', 'keyness', 'cloud', 'related',
    ];
    expect(analysisTools(false)).toEqual(shown);
    expect(analysisTools(true)).toEqual(shown);
  });

  it('the extras of Sources link back to it', () => {
    expect(BACK_LINKS['sources-add']).toBe('sources');
    expect(BACK_LINKS['sources-read']).toBe('sources');
  });

  it('fitTabs shows everything that fits', () => {
    expect(fitTabs([50, 50, 50], 200, 0, 40, [])).toEqual([0, 1, 2]);
  });

  it('fitTabs reserves room for More and folds the rest', () => {
    expect(fitTabs([100, 100, 100, 100], 250, 0, 50, [])).toEqual([0, 1]);
  });

  it('fitTabs keeps the active tab shown by replacing the last one', () => {
    expect(fitTabs([100, 100, 100, 100], 250, 3, 50, [])).toEqual([0, 3]);
    expect(fitTabs([100, 100, 100, 100], 250, 1, 50, [])).toEqual([0, 1]);
  });

  it('fitTabs shows the active tab even when nothing fits', () => {
    expect(fitTabs([100, 100, 100], 50, 2, 40, [])).toEqual([2]);
  });

  it('fitTabs drops tabs until the swapped-in active tab and More fit', () => {
    expect(fitTabs([75, 90, 233], 310, 2, 48, [])).toEqual([2]);
    expect(fitTabs([50, 50, 50, 200], 250, 3, 40, [])).toEqual([3]);
    expect(fitTabs([50, 50, 50, 120], 250, 3, 40, [])).toEqual([0, 3]);
  });

  it('fitTabs keeps only the active tab when it alone overflows', () => {
    expect(fitTabs([75, 90, 400], 310, 2, 48, [])).toEqual([2]);
  });

  it('fitTabs never folds a pinned index, and keeps the active one', () => {
    expect(fitTabs([50, 50, 50, 50], 140, 0, 30, [3])).toEqual([0, 3]);
    expect(fitTabs([50, 50, 50, 50], 140, 1, 30, [3])).toEqual([1, 3]);
    expect(fitTabs([50, 50, 50, 50], 300, 0, 30, [3])).toEqual([0, 1, 2, 3]);
  });
});

<script lang="ts">
  import { onMount } from 'svelte';
  import { corpusStore } from '../lib/corpus.svelte';
  import { fmt, fmtDateTime, t } from '../lib/i18n';
  import { STEPS, type StepId } from '../lib/nav';
  import { progressStore, reloadProgress, stepDone } from '../lib/progress.svelte';
  import { projectOf, reloadProjects } from '../lib/projects.svelte';
  import { hrefFor, stepHref } from '../lib/router.svelte';
  import NoCorpus from '../lib/ui/NoCorpus.svelte';
  import LinkButton from '../lib/ui/LinkButton.svelte';
  import { summaryLine } from '../lib/validate.svelte';

  const uid = $props.id();

  // Step 1 of the job: the state of each step of the working project, with one action each.
  const project = $derived(projectOf(corpusStore.current));
  const hasProject = $derived((corpusStore.current?.project_id ?? null) !== null);

  // Fresh counts on each visit (documents may have changed elsewhere); a failed load keeps what is shown.
  onMount(() => {
    reloadProjects().catch(() => {});
    void reloadProgress();
  });

  const count = (n: number, key: string) => (n === 1 ? t(`${key}1`, { n: fmt(n) }) : t(key, { n: fmt(n) }));

  interface Row {
    id: StepId;
    n: number;
    label: string;
    summary: string;
    action: string;
    href: string;
  }

  const rows = $derived.by((): Row[] => {
    const p = project;
    if (!p) return [];
    const last = progressStore.lastValidation;
    const summary: Record<string, string> = {
      project: `${p.name} · ${p.src_lang} → ${p.tgt_lang}`,
      texts: `${count(p.source_docs, 'ov.texts.docs')} · ${count(p.source_tokens, 'ov.texts.words')}`,
      termbase: [
        progressStore.loaded
          ? progressStore.total === 1
            ? t('ov.tb.entries1', { settled: fmt(progressStore.settled) })
            : t('ov.tb.entries', { n: fmt(progressStore.total), settled: fmt(progressStore.settled) })
          : null,
        count(p.target_docs, 'ov.tb.targetDocs'),
      ]
        .filter(Boolean)
        .join(' · '),
      validate: last ? `${fmtDateTime(last.saved)} · ${summaryLine(last.summary)}` : t('ov.val.none'),
    };
    const action: Record<string, [string, string]> = {
      project: ['ov.edit', hrefFor('projects')],
      texts: ['ov.add', hrefFor('sources-add', { side: 'source' })],
      termbase: ['ov.continue', stepHref('termbase')],
      validate: ['ov.open', hrefFor('validate')],
    };
    return STEPS.filter((s) => s.n).map((s) => ({
      id: s.id,
      n: s.n!,
      label: t(s.label),
      summary: summary[s.id],
      action: t(action[s.id][0]),
      href: action[s.id][1],
    }));
  });
</script>

<div class="page">
  {#if !hasProject}
    {#if corpusStore.loaded}<NoCorpus />{/if}
  {:else if project}
    <h2>{t('ov.title')}</h2>
    <ol class="steps" aria-label={t('ov.steps')}>
      {#each rows as r (r.id)}
        {@const done = stepDone(r.id)}
        <li class="step" class:done aria-labelledby="{uid}-{r.id}">
          <span class="mark" aria-hidden="true">
            {#if done}
              <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M3 8.5 6.5 12 13 4.5" />
              </svg>
            {:else}
              {r.n}
            {/if}
          </span>
          <div class="body">
            <span class="name" id="{uid}-{r.id}">{r.label}</span>
            {#if done}<span class="sr-only">{t('setup.step.done')}</span>{/if}
            <span class="summary">{r.summary}</span>
          </div>
          <LinkButton href={r.href}>{r.action}</LinkButton>
        </li>
      {/each}
    </ol>
  {/if}
</div>

<style>
  .page {
    padding: var(--s-4) var(--page-pad);
  }
  h2 {
    margin: 0 0 var(--s-3);
  }
  .steps {
    display: grid;
    gap: var(--s-2);
    max-width: 44rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .step {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    padding: var(--s-3);
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
  }
  .mark {
    display: flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    border: 1px solid currentColor;
    border-radius: 50%;
    font-size: var(--fs-small);
    font-variant-numeric: tabular-nums;
  }
  .step.done .mark {
    color: var(--status-approved);
  }
  .body {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .name {
    font-weight: 600;
  }
  .summary {
    color: var(--muted);
    overflow-wrap: anywhere;
  }
</style>

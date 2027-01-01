<script>
  // Zeigt allen, was über ein Buch bekannt ist.
  import { api } from './api.js';
  import { mainFields, moreFields } from './fields.js';
  import { locale, t } from './i18n.svelte.js';
  let { id } = $props();

  let info = $state(null);
  let error = $state('');
  $effect(() => {
    api.get(`/books/${id}/info`).then((r) => (info = r), (e) => (error = e.message));
  });
  // Nummer und Titel stehen schon in der Liste.
  const hidden = new Set(['series', 'title', 'number', 'volume', 'count', 'year', 'month', 'day', 'web', 'language', 'format']);
  const facts = $derived([...mainFields(), ...moreFields()].filter(([key]) => info?.[key] && !hidden.has(key)));
  const date = $derived.by(() => {
    const { year, month, day } = info ?? {};
    if (!year || !month) return year;
    const shape = { year: 'numeric', month: 'long', ...(day && { day: 'numeric' }) };
    return new Date(year, month - 1, day || 1).toLocaleDateString(locale(), shape);
  });
</script>

{#if error}<p class="error" role="alert">{error}</p>{/if}
{#if info}
  <div class="stack">
    {#if info.summary}<p class="summary">{info.summary}</p>{/if}
    <dl>
      {#if date}<dt>{t('Erschienen')}</dt><dd>{date}</dd>{/if}
      {#each facts as [key, label] (key)}<dt>{label}</dt><dd>{info[key]}</dd>{/each}
    </dl>
    {#if /^https?:\/\//.test(info.web ?? '')}<p><a href={info.web.split(' ')[0]} target="_blank" rel="noreferrer">{new URL(info.web.split(' ')[0]).hostname}</a></p>{/if}
  </div>
{/if}

<style>
  .summary { white-space: pre-line; max-width: 68ch; }
  dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 4px 16px; margin: 0; }
  dt { color: var(--muted); }
  dd { margin: 0; overflow-wrap: anywhere; }
</style>

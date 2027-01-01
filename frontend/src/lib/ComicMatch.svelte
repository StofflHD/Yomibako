<script>
  // Sucht eine Comicreihe und legt ihre Hefte neben die eigenen Bücher.
  import { untrack } from 'svelte';
  import { api, coverUrl } from './api.js';
  import { choice, cover, fits, issuesOf, NAMES, search, take, unmatch } from './comics.svelte.js';
  import { t } from './i18n.svelte.js';
  import SourceChoice from './SourceChoice.svelte';
  import { translateMissing } from './translator.svelte.js';
  let { series, sources, matched = false, onchange } = $props();

  untrack(() => {
    if (!sources.includes(choice.source)) choice.source = sources[0];
  });
  let q = $state(untrack(() => series.title.replace(/\([^)]*\)/g, ' ').replace(/\s+/g, ' ').trim() || series.title));
  let results = $state(null);
  let volume = $state(null);
  let issues = $state([]);
  let rows = $state([]);
  let busy = $state('');
  let error = $state('');

  async function run(label, action) {
    busy = label;
    error = '';
    try {
      await action();
    } catch (e) {
      error = e.message;
    }
    busy = '';
  }
  const find = () => run(t('Sucht …'), async () => {
    results = volume = null;
    results = await search(series.id, q);
  });
  const open = (entry) => run(t('Lädt …'), async () => {
    const [found, { books }] = await Promise.all([issuesOf(series.id, entry.id), api.get(`/series/${series.id}`)]);
    issues = found.issues;
    rows = found.pairs.map((pair) => ({ book: books.find((b) => b.id === pair.book_id), issue: pair.issue_id, done: pair.done && pair.issue_id, use: !!pair.issue_id, fits: undefined })).filter((r) => r.book);
    volume = entry;
    for (const row of rows) compare(row);
  });
  async function compare(row) {
    const { issue } = row;
    row.fits = undefined;
    if (!issue) return;
    const result = await fits({ book_id: row.book.id, issue_id: issue }).catch(() => null);
    if (row.issue === issue) row.fits = result;
  }
  function pick(row) {
    row.use = !!row.issue;
    compare(row);
  }
  const chosen = $derived(rows.filter((r) => r.use && r.issue));
  const save = () => run(t('Lädt …'), async () => {
    await take(series.id, volume.id, chosen.map((r) => ({ book_id: r.book.id, issue_id: r.issue, done: r.done === r.issue })), (n, all) => (busy = t('{0} von {1} …', n, all)));
    translateMissing();
    await onchange(volume.id);
  });
  const remove = () => run(t('Lädt …'), async () => {
    await unmatch(series.id);
    await onchange(null);
  });
  const name = (issue) => [issue.number && t('Nr. {0}', issue.number), issue.title, issue.date.slice(0, 7)].filter(Boolean).join(', ');
  const facts = (v) => [v.publisher, v.year, v.count && t('{0} Hefte', v.count)].filter(Boolean).join(', ');
</script>

<div class="stack">
  {#if volume}
    <div class="row spread">
      <p><strong>{volume.title}</strong>{' '}<span class="muted">{facts(volume)}</span></p>
      <button class="quiet" onclick={() => (volume = null)} disabled={!!busy}>{t('Andere Reihe')}</button>
    </div>
    <ul class="list">
      {#each rows as row (row.book.id)}
        <li class="pair">
          <input type="checkbox" bind:checked={row.use} disabled={!row.issue} aria-label={t('{0} übernehmen', row.book.title)} />
          <img src={coverUrl(row.book.id, row.book.version)} alt="" loading="lazy" />
          {#if row.issue}{#key row.issue}<img src={cover(`i${row.issue}`)} alt="" loading="lazy" onerror={(e) => (e.currentTarget.style.visibility = 'hidden')} />{/key}{:else}<span></span>{/if}
          <div>
            <strong>{row.book.title}</strong>
            <select bind:value={row.issue} onchange={() => pick(row)} aria-label={t('Heft zu {0}', row.book.title)}>
              <option value={null}>{t('Keins')}</option>
              {#each issues as issue (issue.id)}<option value={issue.id}>{name(issue)}</option>{/each}
            </select>
            {#if row.issue && row.done === row.issue}<p class="muted">{t('Schon übernommen')}</p>
            {:else if row.issue && row.fits === true}<p class="muted">{t('Cover passt')}</p>
            {:else if row.issue && row.fits === false}<p class="error">{t('Cover weicht ab, bitte vergleichen')}</p>{/if}
          </div>
        </li>
      {/each}
    </ul>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <div><button class="primary" onclick={save} disabled={!!busy || !chosen.length}>{busy || (chosen.length === 1 ? t('1 Heft übernehmen') : t('{0} Hefte übernehmen', chosen.length))}</button></div>
  {:else}
    <SourceChoice {sources} disabled={!!busy} onchange={() => (results = null)} />
    <form class="row" onsubmit={(event) => { event.preventDefault(); find(); }}>
      <input type="search" bind:value={q} aria-label={t('Comicreihe')} required />
      <button class="primary" disabled={!!busy}>{busy || t('Reihe suchen')}</button>
    </form>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    {#if results?.length}
      <ul class="list">
        {#each results as entry (entry.id)}
          <li class="volume" class:bare={!entry.cover}>
            {#if entry.cover}<img src={cover(`v${entry.id}`)} alt="" loading="lazy" />{/if}
            <div>
              <strong>{entry.title}</strong>
              <p>{facts(entry)}</p>
              {#if entry.notes}<p class="muted summary">{entry.notes}</p>{/if}
              <p class="muted summary">{entry.summary}</p>
              <div class="row">
                <button onclick={() => open(entry)} disabled={!!busy} aria-label={t('{0} auswählen', `${entry.title} (${entry.year ?? '?'})`)}>{t('Auswählen')}</button>
                {#if entry.url}<a href={entry.url} target="_blank" rel="noreferrer">{t('Ansehen bei {0}', NAMES[choice.source])}</a>{/if}
              </div>
            </div>
          </li>
        {/each}
      </ul>
    {:else if results}<p>{t('Nichts gefunden. Versuch es mit einem anderen Titel, einer anderen Sprache oder Quelle.')}</p>{/if}
    {#if matched}<div><button class="quiet danger" onclick={remove} disabled={!!busy}>{t('Zuordnung entfernen')}</button></div>{/if}
  {/if}
</div>

<style>
  form input { flex: 1; min-width: 0; }
  li { display: grid; gap: 14px; align-items: start; }
  .volume { grid-template-columns: 84px minmax(0, 1fr); }
  .volume.bare { grid-template-columns: minmax(0, 1fr); }
  .pair { grid-template-columns: 20px 64px 64px minmax(0, 1fr); }
  .pair input { width: 18px; height: 18px; min-height: 0; margin: 2px 0 0; }
  select { width: 100%; margin-top: 6px; }
  img { width: 100%; border-radius: 4px; }
  p { margin: 0; overflow-wrap: anywhere; }
  .summary { display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; margin: 4px 0 8px; }
  @media (max-width: 480px) { form { display: grid; } .pair { grid-template-columns: 20px 48px 48px minmax(0, 1fr); gap: 8px; } }
</style>

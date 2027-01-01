<script>
  // Sucht eine Serie bei AniList und übernimmt den bestätigten Treffer.
  import { language, t, tr } from './i18n.svelte.js';
  import { onDestroy, untrack } from 'svelte';
  import { api } from './api.js';
  import { toGerman, translateMissing } from './translator.svelte.js';
  let { series, matched = false, onchange } = $props();

  // Zusätze wie „(Deluxe Edition)“ stören die Suche.
  let q = $state(untrack(() => series.title.replace(/\([^)]*\)/g, ' ').replace(/\s+/g, ' ').trim() || series.title));
  let results = $state(null);
  let cover = $state(true);
  // Gilt für alle das Cover aus dem Buch, stellt sich die Frage hier nicht.
  let ask = $state(false);
  api.get('/admin/metadata').then((data) => (ask = data.covers === 'anilist'));
  let busy = $state(false);
  let error = $state('');

  async function run(action) {
    busy = true;
    error = '';
    try {
      await action();
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }
  const search = () => run(async () => {
    results = null;
    results = await api.get(`/admin/metadata/${series.id}/search?q=${encodeURIComponent(q)}`);
    if (language() === 'de') preview(results);
  });
  // Nach und nach; bis dahin steht der englische Text da.
  async function preview(list) {
    for (const media of list) {
      if (results !== list) return;
      try {
        if (media.summary) media.summary = await toGerman(media.summary);
      } catch {
        return; // den Grund nennt die Verwaltung
      }
    }
  }
  onDestroy(() => (results = null));
  const choose = (id) => run(async () => {
    await api.put(`/admin/metadata/${series.id}`, { anilist_id: id, cover });
    translateMissing();
    await onchange(id);
  });
  const remove = () => run(async () => {
    await api.delete(`/admin/metadata/${series.id}`);
    await onchange(null);
  });
  const facts = (media) => [media.writer, media.year, tr(media.status), media.volumes && t('{0} Bände', media.volumes)].filter(Boolean).join(', ');
</script>

<div class="stack">
  <form class="row" onsubmit={(event) => { event.preventDefault(); search(); }}>
    <input type="search" bind:value={q} aria-label={t('Bei AniList suchen')} required />
    <button class="primary" disabled={busy}>{t('Bei AniList suchen')}</button>
  </form>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if results?.length}
    {#if ask}<label class="check"><input type="checkbox" bind:checked={cover} />{t('Cover mit übernehmen')}</label>{/if}
    <ul class="list">
      {#each results as media (media.id)}
        <li>
          {#if media.adult}<span class="adult">{t('Ab 18')}</span>{:else if media.cover_url}<img src="/api/admin/metadata/covers/{media.id}" alt="" />{:else}<span></span>{/if}
          <div>
            <strong>{media.title}</strong>
            {#if media.other_titles.length}<p class="muted">{media.other_titles.join(' · ')}</p>{/if}
            <p>{facts(media)}</p>
            <p class="muted summary">{media.summary}</p>
            <div class="row">
              <button onclick={() => choose(media.id)} disabled={busy} aria-label={t('{0} übernehmen', media.title)}>{t('Übernehmen')}</button>
              <a href={media.url} target="_blank" rel="noreferrer">{t('Bei AniList ansehen')}</a>
            </div>
          </div>
        </li>
      {/each}
    </ul>
  {:else if results}<p>{t('Nichts gefunden. Versuch es mit dem englischen oder japanischen Titel.')}</p>{/if}
  {#if matched}<div><button class="quiet danger" onclick={remove} disabled={busy}>{t('AniList-Daten entfernen')}</button></div>{/if}
</div>

<style>
  form input { flex: 1; min-width: 0; }
  li { display: grid; grid-template-columns: 84px minmax(0, 1fr); gap: 16px; align-items: start; }
  img { width: 100%; border-radius: 4px; }
  .adult { display: grid; place-items: center; aspect-ratio: 2 / 3; border-radius: 4px; background: var(--line); color: var(--muted); }
  p { margin: 0; overflow-wrap: anywhere; }
  .summary { display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; margin: 4px 0 8px; }
  .check { display: flex; align-items: center; gap: 8px; }
  .check input { flex: none; width: 18px; height: 18px; min-height: 0; margin: 0; }
  @media (max-width: 480px) { form { display: grid; } }
</style>

<script>
  import { t } from '../lib/i18n.svelte.js';
  import { untrack } from 'svelte';
  import { api } from '../lib/api.js';
  import Kinds from '../lib/Kinds.svelte';
  import { app } from '../lib/state.svelte.js';

  // Suche und Filter stehen in der Adresse, damit „Zurück“ sie wiederherstellt.
  const initial = app.route.query;
  let q = $state(initial.get('q') ?? '');
  let status = $state(initial.get('status') ?? 'all');
  let sort = $state(initial.get('sort') ?? 'title');
  let series = $state(null);
  let latest = 0;
  let heading = $state();
  let screen = $state(0);
  let length = $state(0);

  $effect(() => {
    const query = new URLSearchParams({ q, status, sort }).toString();
    const run = ++latest;
    const timer = setTimeout(async () => {
      history.replaceState(null, '', `#/library?${query}`);
      const result = await api.get(`/series?${query}`);
      if (run === latest) series = result;
    }, untrack(() => series) ? 200 : 0); // sonst löst jedes Ergebnis die nächste Abfrage aus
    return () => clearTimeout(timer);
  });

  function toTop() {
    window.scrollTo(0, 0);
    heading.focus({ preventScroll: true }); // mit der Tastatur geht es oben weiter
  }
</script>

<svelte:window bind:innerHeight={screen} />

<div class="stack">
  <h1 bind:this={heading} tabindex="-1">{t('Bibliothek')}</h1>
  <div class="row">
    <input class="search" type="search" placeholder={t('Titel oder Autor suchen')} aria-label={t('Titel oder Autor suchen')} bind:value={q} />
    <select aria-label={t('Lesestatus')} bind:value={status}>
      <option value="all">{t('Alle')}</option>
      <option value="unread">{t('Ungelesen')}</option>
      <option value="reading">{t('Angefangen')}</option>
      <option value="read">{t('Gelesen')}</option>
      <option value="favorites">{t('Favoriten')}</option>
      <option value="hidden">{t('Ausgeblendet')}</option>
    </select>
    <select aria-label={t('Sortierung')} bind:value={sort}>
      <option value="title">{t('Nach Titel')}</option>
      <option value="new">{t('Neueste zuerst')}</option>
      <option value="recent">{t('Zuletzt gelesen')}</option>
    </select>
  </div>
  {#if series?.length}
    <div bind:clientHeight={length}>
      <Kinds mangas={series.filter((s) => !s.comic)} comics={series.filter((s) => s.comic)} />
    </div>
    {#if length > screen}<button class="top" onclick={toTop}>{t('Zum Anfang')}</button>{/if}
  {:else if series}
    <p class="muted">{t('Keine Serie gefunden.')}</p>
  {/if}
</div>

<style>
  .search { flex: 1 1 240px; }
  select { flex: 0 1 auto; }
  h1:focus { outline: none; }
  .top { justify-self: center; }
</style>

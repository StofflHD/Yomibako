<script>
  import { t } from '../lib/i18n.svelte.js';
  import Cover from '../lib/Cover.svelte';
  import Grid from '../lib/Grid.svelte';
  import { offline, removeBooks, size } from '../lib/offline.svelte.js';
  import { getPlace } from '../lib/places.js';
  import { app, owner } from '../lib/state.svelte.js';
  let { retry } = $props();

  const books = $derived(
    Object.values(offline.books).sort((a, b) =>
      a.series_title.localeCompare(b.series_title, 'de') || a.title.localeCompare(b.title, 'de', { numeric: true })),
  );
  const subtitle = (book) => {
    if (offline.jobs[book.id] !== undefined) return t('{0} · lädt, {1} %', book.title, Math.floor(offline.jobs[book.id] * 100));
    if (!book.complete) return t('{0} · unvollständig', book.title);
    const page = getPlace(book.id, owner());
    return page === undefined ? t('{0} · {1} Seiten', book.title, book.page_count) : t('{0} · Seite {1} von {2}', book.title, page + 1, book.page_count);
  };
  function remove(book) {
    if (confirm(t('„{0}, {1}“ von diesem Gerät entfernen? Dein Lesestand auf dem Server bleibt.', book.series_title, book.title))) removeBooks([book.id]);
  }
</script>

<div class="stack">
  <h1>{t('Offline')}</h1>
  {#if app.offline}
    <div class="row spread panel">
      <p>{t('Keine Verbindung zum Server. Gespeicherte Bücher kannst du weiterlesen, dein Lesestand wird später übertragen.')}</p>
      <button onclick={retry}>{t('Erneut versuchen')}</button>
    </div>
  {/if}
  {#if books.length}
    <p class="muted">{t('Auf diesem Gerät gespeichert: {0}', size(books.reduce((sum, book) => sum + book.size, 0)))}</p>
    <Grid>
      {#each books as book (book.id)}
        <div class="item">
          <Cover href="#/{book.complete ? 'read' : 'series'}/{book.complete ? book.id : book.series_id}" id={book.id} version={book.version} title={book.series_title} subtitle={subtitle(book)} />
          <button class="quiet danger" onclick={() => remove(book)} aria-label={t('{0}, {1} entfernen', book.series_title, book.title)}>{t('Entfernen')}</button>
        </div>
      {/each}
    </Grid>
  {:else}
    <p>{t('Noch nichts gespeichert. Öffne eine Serie und tippe bei einem Buch auf „Offline speichern“.')}</p>
  {/if}
</div>

<style>
  .item { min-width: 0; }
  .panel p { flex: 1; min-width: 220px; margin: 0; }
</style>

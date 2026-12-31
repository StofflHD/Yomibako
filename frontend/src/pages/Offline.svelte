<script>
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
    if (offline.jobs[book.id] !== undefined) return `${book.title} · lädt, ${Math.floor(offline.jobs[book.id] * 100)} %`;
    if (!book.complete) return `${book.title} · unvollständig`;
    const page = getPlace(book.id, owner());
    return page === undefined ? `${book.title} · ${book.page_count} Seiten` : `${book.title} · Seite ${page + 1} von ${book.page_count}`;
  };
  function remove(book) {
    if (confirm(`„${book.series_title}, ${book.title}“ von diesem Gerät entfernen? Dein Lesestand auf dem Server bleibt.`)) removeBooks([book.id]);
  }
</script>

<div class="stack">
  <h1>Offline</h1>
  {#if app.offline}
    <div class="row spread panel">
      <p>Keine Verbindung zum Server. Gespeicherte Bücher kannst du weiterlesen, dein Lesestand wird später übertragen.</p>
      <button onclick={retry}>Erneut versuchen</button>
    </div>
  {/if}
  {#if books.length}
    <p class="muted">Auf diesem Gerät gespeichert: {size(books.reduce((sum, book) => sum + book.size, 0))}</p>
    <Grid>
      {#each books as book (book.id)}
        <div class="item">
          <Cover href="#/{book.complete ? 'read' : 'series'}/{book.complete ? book.id : book.series_id}" id={book.id} version={book.version} title={book.series_title} subtitle={subtitle(book)} />
          <button class="quiet danger" onclick={() => remove(book)} aria-label="{book.series_title}, {book.title} entfernen">Entfernen</button>
        </div>
      {/each}
    </Grid>
  {:else}
    <p>Noch nichts gespeichert. Öffne eine Serie und tippe bei einem Buch auf „Offline speichern“.</p>
  {/if}
</div>

<style>
  .item { min-width: 0; }
  .panel p { flex: 1; min-width: 220px; margin: 0; }
</style>

<script>
  import { api } from '../lib/api.js';
  import Cover from '../lib/Cover.svelte';
  import Grid from '../lib/Grid.svelte';
  import SeriesCover from '../lib/SeriesCover.svelte';
  import { app, toast } from '../lib/state.svelte.js';

  let data = $state(null);
  let editing = $state(false);
  let busy = $state(false);
  async function load() {
    data = await api.get('/home');
    if (!data.reading.length) editing = false;
  }
  load();

  async function change(book, path, body, message) {
    busy = true;
    try {
      await api.put(`/books/${book.id}/${path}`, body);
      toast(`${book.series_title}, ${book.title}: ${message}`);
      await load();
    } finally {
      busy = false;
    }
  }
  const hide = (book) => change(book, 'hide', undefined, 'ausgeblendet');
  const finish = (book) => change(book, 'read', { completed: true }, 'als gelesen markiert');
  function reset(book) {
    if (!confirm(`Fortschritt von „${book.series_title}, ${book.title}“ zurücksetzen? Lesezeichen bleiben erhalten.`)) return;
    change(book, 'read', { completed: false }, 'Fortschritt zurückgesetzt');
  }
</script>

{#if data}
  <div class="stack sections">
    {#if data.reading.length}
      <section class="stack">
        <div class="row spread">
          <h1>Weiterlesen</h1>
          <button onclick={() => (editing = !editing)} aria-pressed={editing}>{editing ? 'Fertig' : 'Bearbeiten'}</button>
        </div>
        {#if editing}<p class="muted">Ausgeblendete Bücher behalten ihren Lesestand und erscheinen wieder, sobald du sie öffnest.</p>{/if}
        <Grid>
          {#each data.reading as book (book.id)}
            <div class="item">
            <Cover
              href="#/read/{book.id}" id={book.id} version={book.version} available={book.available} title={book.series_title}
              subtitle="{book.title} · Seite {book.page + 1} von {book.page_count}"
              progress={(book.page + 1) / book.page_count}
            />
            {#if editing}
              <div class="actions" role="group" aria-label="{book.series_title}, {book.title}">
                <button disabled={busy} onclick={() => hide(book)}>Ausblenden</button>
                <button disabled={busy} onclick={() => finish(book)}>Gelesen</button>
                <button class="quiet danger" disabled={busy} onclick={() => reset(book)}>Zurücksetzen</button>
              </div>
            {/if}
            </div>
          {/each}
        </Grid>
      </section>
    {/if}
    {#if data.up_next.length}
      <section class="stack">
        <h1>Als Nächstes</h1>
        <Grid>
          {#each data.up_next as book (book.id)}
            <Cover href="#/read/{book.id}" id={book.id} version={book.version} available={book.available} title={book.series_title} subtitle={book.title} fresh={book.fresh ? 'Neu' : ''} />
          {/each}
        </Grid>
      </section>
    {/if}
    {#if data.new_series.length}
      <section class="stack">
        <h1>Neu hinzugefügt</h1>
        <Grid>{#each data.new_series as series (series.id)}<SeriesCover {series} />{/each}</Grid>
      </section>
    {:else}
      <section class="stack">
        <h1>Noch keine Mangas</h1>
        {#if app.user.role === 'admin'}
          <p>Lade unter „Dateien“ Bücher hoch oder lege CBZ, CBR, PDF und Bildordner in den Medienordner.</p>
          <a class="button" href="#/files" style="justify-self: start">Zu den Dateien</a>
        {:else}
          <p>Sobald Mangas im Medienordner liegen, erscheinen sie hier.</p>
        {/if}
      </section>
    {/if}
  </div>
{/if}

<style>
  .sections { gap: 48px; }
  .item { min-width: 0; }
  .actions { display: grid; gap: 6px; margin-top: 10px; }
  .actions button { padding: 0 6px; font-size: 0.9rem; }
</style>

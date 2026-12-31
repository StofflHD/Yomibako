<script>
  import { api } from '../lib/api.js';
  import Cover from '../lib/Cover.svelte';
  import Grid from '../lib/Grid.svelte';
  import SeriesCover from '../lib/SeriesCover.svelte';
  import { app } from '../lib/state.svelte.js';

  let data = $state(null);
  api.get('/home').then((result) => (data = result));
</script>

{#if data}
  <div class="stack sections">
    {#if data.reading.length}
      <section class="stack">
        <h1>Weiterlesen</h1>
        <Grid>
          {#each data.reading as book (book.id)}
            <Cover
              href="#/read/{book.id}" id={book.id} version={book.version} title={book.series_title}
              subtitle="{book.title} · Seite {book.page + 1} von {book.page_count}"
              progress={(book.page + 1) / book.page_count}
            />
          {/each}
        </Grid>
      </section>
    {/if}
    {#if data.up_next.length}
      <section class="stack">
        <h1>Als Nächstes</h1>
        <Grid>
          {#each data.up_next as book (book.id)}
            <Cover href="#/read/{book.id}" id={book.id} version={book.version} title={book.series_title} subtitle={book.title} />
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
          <p>Lege CBZ-Dateien oder Bildordner in den Medienordner. In der Verwaltung siehst du den Pfad und den Stand des Scans.</p>
          <a class="button" href="#/admin" style="justify-self: start">Zur Verwaltung</a>
        {:else}
          <p>Sobald Mangas im Medienordner liegen, erscheinen sie hier.</p>
        {/if}
      </section>
    {/if}
  </div>
{/if}

<style>
  .sections { gap: 48px; }
</style>

<script>
  import { t } from '../lib/i18n.svelte.js';
  import { api } from '../lib/api.js';
  import Cover from '../lib/Cover.svelte';
  import Grid from '../lib/Grid.svelte';
  import SeriesCover from '../lib/SeriesCover.svelte';
  import { app, toast } from '../lib/state.svelte.js';

  let data = $state(null);
  let editing = $state(false);
  let sorting = $state(false); // „Als Nächstes“ bearbeiten
  let busy = $state(false);
  async function load() {
    data = await api.get('/home');
    if (!data.reading.length) editing = false;
    if (!data.up_next.length) sorting = false;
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
  async function hideSeries(book) {
    busy = true;
    try {
      await api.put(`/series/${book.series_id}/hidden`);
      toast(t('Ausgeblendet. Du findest die Serie in der Bibliothek unter „Ausgeblendet“.'));
      await load();
    } finally {
      busy = false;
    }
  }
  const hide = (book) => change(book, 'hide', undefined, t('ausgeblendet'));
  const finish = (book) => change(book, 'read', { completed: true }, t('als gelesen markiert'));
  function reset(book) {
    if (!confirm(t('Fortschritt von „{0}, {1}“ zurücksetzen? Lesezeichen bleiben erhalten.', book.series_title, book.title))) return;
    change(book, 'read', { completed: false }, t('Fortschritt zurückgesetzt'));
  }
</script>

{#if data}
  <div class="stack sections">
    {#if data.reading.length}
      <section class="stack">
        <div class="row spread">
          <h1>{t('Weiterlesen')}</h1>
          <button onclick={() => (editing = !editing)} aria-pressed={editing}>{editing ? t('Fertig') : t('Bearbeiten')}</button>
        </div>
        {#if editing}<p class="muted">{t('Ausgeblendete Bücher behalten ihren Lesestand und erscheinen wieder, sobald du sie öffnest.')}</p>{/if}
        <Grid>
          {#each data.reading as book (book.id)}
            <div class="item">
            <Cover
              href="#/read/{book.id}" id={book.id} version={book.version} available={book.available} title={book.series_title}
              subtitle={t('{0} · Seite {1} von {2}', book.title, book.page + 1, book.page_count)}
              progress={(book.page + 1) / book.page_count}
            />
            {#if editing}
              <div class="actions" role="group" aria-label="{book.series_title}, {book.title}">
                <button disabled={busy} onclick={() => hide(book)}>{t('Ausblenden')}</button>
                <button disabled={busy} onclick={() => finish(book)}>{t('Gelesen')}</button>
                <button class="quiet danger" disabled={busy} onclick={() => reset(book)}>{t('Zurücksetzen')}</button>
              </div>
            {/if}
            </div>
          {/each}
        </Grid>
      </section>
    {/if}
    {#if data.up_next.length}
      <section class="stack">
        <div class="row spread">
          <h1>{t('Als Nächstes')}</h1>
          <button onclick={() => (sorting = !sorting)} aria-pressed={sorting} aria-label={sorting ? t('„Als Nächstes“ fertig bearbeitet') : t('„Als Nächstes“ bearbeiten')}>{sorting ? t('Fertig') : t('Bearbeiten')}</button>
        </div>
        <Grid>
          {#each data.up_next as book (book.id)}
            <div class="item">
              <Cover href="#/read/{book.id}" id={book.id} version={book.version} available={book.available} title={book.series_title} subtitle={book.title} fresh={book.fresh ? t('Neu') : ''} />
              {#if sorting}<div class="actions"><button disabled={busy} onclick={() => hideSeries(book)} aria-label={t('Serie {0} ausblenden', book.series_title)}>{t('Serie ausblenden')}</button></div>{/if}
            </div>
          {/each}
        </Grid>
      </section>
    {/if}
    {#if data.new_mangas.length || data.new_comics.length}
      <section class="stack">
        <h1>{t('Neu hinzugefügt')}</h1>
        <div class="columns">
          {#each [[t('Mangas'), data.new_mangas], [t('Comics'), data.new_comics]] as [name, entries] (name)}
            {#if entries.length}
              <section class="stack" aria-label={name}>
                <h2>{name}</h2>
                <Grid>
                  {#each entries as entry (`${entry.series_id ? 'b' : 's'}${entry.id}`)}
                    {#if entry.series_id}
                      <Cover href="#/read/{entry.id}" id={entry.id} version={entry.version} available={entry.available} title={entry.title} done={entry.completed} />
                    {:else}<SeriesCover series={entry} />{/if}
                  {/each}
                </Grid>
              </section>
            {/if}
          {/each}
        </div>
      </section>
    {:else if data.empty}
      <section class="stack">
        <h1>{t('Noch keine Mangas')}</h1>
        {#if app.user.role === 'admin'}
          <p>{t('Lade unter „Dateien“ Bücher hoch oder lege CBZ, CBR, CB7, PDF und Bildordner in den Medienordner.')}</p>
          <a class="button" href="#/files" style="justify-self: start">{t('Zu den Dateien')}</a>
        {:else}
          <p>{t('Sobald Mangas im Medienordner liegen, erscheinen sie hier.')}</p>
        {/if}
      </section>
    {/if}
  </div>
{/if}

<style>
  .sections { gap: 48px; }
  .item { min-width: 0; }
  .columns { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 48px; }
  .columns section { align-content: start; }
  @media (max-width: 800px) { .columns { grid-auto-flow: row; gap: 36px; } }
  .actions { display: grid; gap: 6px; margin-top: 10px; }
  .actions button { padding: 0 6px; font-size: 0.9rem; }
</style>

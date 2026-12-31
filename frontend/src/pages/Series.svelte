<script>
  import { api, coverUrl, seriesCoverUrl } from '../lib/api.js';
  import Match from '../lib/Match.svelte';
  import { isSaved, offline, removeBooks, saveBook } from '../lib/offline.svelte.js';
  import { app, toast } from '../lib/state.svelte.js';

  const id = app.route.id;
  let series = $state(null);
  let error = $state('');

  const load = () => api.get(`/series/${id}`).then((r) => (series = r), (e) => (error = e.message));
  load();
  let metadata = $state(false); // AniList eingeschaltet, nur für Admins
  if (app.user.role === 'admin') api.get('/admin/metadata').then((r) => (metadata = r.enabled), () => {});
  let editing = $state(false);

  const readable = $derived(series?.books.filter((b) => !b.error) ?? []);
  const cover = $derived(readable[0]);
  const started = $derived(readable.some((b) => b.read_at));
  const allRead = $derived(series?.books.every((b) => b.completed));
  // Zuletzt angefangenes Buch, sonst das erste ungelesene, sonst von vorn.
  const current = $derived(
    readable.filter((b) => b.read_at && !b.completed).sort((a, b) => b.read_at - a.read_at)[0] ??
      readable.find((b) => !b.completed) ??
      readable[0],
  );

  async function markAll() {
    if (started && !allRead && !confirm('Alle Bücher dieser Serie als gelesen markieren?')) return;
    if (allRead && !confirm('Lesefortschritt der ganzen Serie zurücksetzen?')) return;
    await api.put(`/series/${id}/read`, { completed: !allRead });
    await load();
  }
  async function keep(book) {
    if (offline.jobs[book.id] !== undefined || isSaved(book)) return removeBooks([book.id]);
    try {
      await saveBook(book);
      if (isSaved(book)) toast(`${book.title} ist jetzt offline lesbar.`);
    } catch (e) {
      toast(e.message);
    }
  }
  async function mark(book) {
    await api.put(`/books/${book.id}/read`, { completed: !book.completed });
    await load();
  }
</script>

{#if error}
  <div class="stack"><p>{error}</p><p><a href="#/library">Zur Bibliothek</a></p></div>
{:else if series}
  <div class="layout">
    {#if cover}<img class="cover" src={series.art ? seriesCoverUrl(series.id, series.art) : coverUrl(cover.id, cover.version)} alt="" />{/if}
    <div class="stack">
      <div>
        <h1>{series.title}</h1>
        {#if series.writer}<p class="muted">{series.writer}</p>{/if}
      </div>
      {#if series.info.url}
        <p class="muted">
          {[...series.info.genres, series.info.status, series.info.volumes && `insgesamt ${series.info.volumes} Bände`].filter(Boolean).join(', ')}
          <a href={series.info.url} target="_blank" rel="noreferrer">AniList</a>
        </p>
      {/if}
      {#if series.summary}<p class="summary">{series.summary}</p>{/if}
      <div class="row">
        {#if current}
          <a class="button primary" href="#/read/{current.id}">
            {allRead ? 'Noch einmal lesen' : started ? 'Weiterlesen' : 'Lesen'}
          </a>
        {/if}
        <button onclick={markAll}>{allRead ? 'Fortschritt zurücksetzen' : 'Alles als gelesen markieren'}</button>
        {#if metadata}<button class="quiet" onclick={() => (editing = !editing)} aria-expanded={editing}>Metadaten</button>{/if}
      </div>
      {#if editing}
        <section class="panel" aria-label="Metadaten">
          <Match {series} matched={!!series.anilist_id} onchange={() => { editing = false; return load(); }} />
        </section>
      {/if}
      {#if !series.books.every((b) => b.available)}
        <p class="away">Die blassen Bücher liegen auf dem NAS und sind gerade nicht erreichbar. Lesbar sind sie, sobald es wieder an ist.</p>
      {/if}
      <ul class="list">
        {#each series.books as book (book.id)}
          <li>
            {#if book.error}
              <div class="book"><strong>{book.title}</strong><span class="error">Nicht lesbar. {book.error}</span></div>
            {:else}
              <a class={['book', { completed: book.completed, faded: !book.available && !isSaved(book) }]} href="#/read/{book.id}">
                <strong>{book.title}{#if book.fresh}{' '}<span class="fresh">Neu</span>{/if}</strong>
                <span class="muted">
                  {#if isSaved(book)}Offline gespeichert,{' '}{/if}{#if !book.available}{isSaved(book) ? `${book.page_count} Seiten` : 'Nicht erreichbar'}{:else if book.completed}Gelesen, {book.page_count} Seiten
                  {:else if book.read_at}Seite {book.page + 1} von {book.page_count}
                  {:else}{book.page_count} Seiten{/if}
                </span>
              </a>
              <div class="actions">
                <button class="quiet muted" onclick={() => mark(book)} aria-label="{book.title} als {book.completed ? 'ungelesen' : 'gelesen'} markieren">
                  Als {book.completed ? 'ungelesen' : 'gelesen'} markieren
                </button>
                {#if offline.supported}
                  {@const job = offline.jobs[book.id]}
                  <button class="quiet muted" onclick={() => keep(book)} disabled={!book.available && !isSaved(book)} aria-label="{book.title}: {job !== undefined ? 'Speichern abbrechen' : isSaved(book) ? 'Offline entfernen' : 'Offline speichern'}">
                    {job !== undefined ? `Lädt … ${Math.floor(job * 100)} %` : isSaved(book) ? 'Offline entfernen' : 'Offline speichern'}
                  </button>
                {/if}
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    </div>
  </div>
{/if}

<style>
  .layout { display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 36px; align-items: start; }
  .cover { width: 100%; border-radius: 4px; }
  .summary { max-width: 68ch; white-space: pre-line; }
  li { display: flex; align-items: center; gap: 12px; }
  .book { flex: 1; min-width: 0; display: grid; text-decoration: none; }
  a.book:hover strong { color: var(--accent); }
  .away { padding: 10px 14px; border-left: 3px solid var(--accent); background: var(--panel); }
  .faded { opacity: 0.55; }
  .fresh { margin-left: 4px; padding: 1px 7px; border-radius: 4px; background: var(--accent); color: var(--on-accent); font-size: 0.75rem; font-weight: 600; }
  .completed strong { font-weight: 500; color: var(--muted); }
  .actions { display: flex; }
  .actions button { text-align: right; font-variant-numeric: tabular-nums; }
  @media (max-width: 700px) {
    .layout { grid-template-columns: 1fr; gap: 20px; }
    .cover { width: 150px; }
    .actions { display: grid; justify-items: end; }
    .actions button { max-width: 130px; padding: 0; line-height: 1.25; }
  }
</style>

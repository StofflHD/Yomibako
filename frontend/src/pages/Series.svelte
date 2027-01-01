<script>
  import { language, t, tr } from '../lib/i18n.svelte.js';
  import { api, coverUrl, seriesCoverUrl } from '../lib/api.js';
  import { translateMissing } from '../lib/translator.svelte.js';
  import AddToList from '../lib/AddToList.svelte';
  import BookDetails from '../lib/BookDetails.svelte';
  import BookTags from '../lib/BookTags.svelte';
  import ComicMatch from '../lib/ComicMatch.svelte';
  import EditSeries from '../lib/EditSeries.svelte';
  import Match from '../lib/Match.svelte';
  import { isSaved, offline, removeBooks, saveBook } from '../lib/offline.svelte.js';
  import { app, toast } from '../lib/state.svelte.js';

  const id = app.route.id;
  let series = $state(null);
  let error = $state('');

  const load = () => api.get(`/series/${id}`).then((r) => (series = r), (e) => (error = e.message));
  load();
  async function translate() {
    await translateMissing();
    if ((series?.anilist_id || series?.comicvine_id) && !series.translated) await load();
  }
  const admin = app.user.role === 'admin';
  // Eingeschaltete Quellen, nur für Admins
  let metadata = $state(false);
  let comicSources = $state([]);
  if (admin) Promise.all([api.get('/admin/metadata'), api.get('/admin/comics')]).then(([anilist, comics]) => {
    metadata = anilist.enabled;
    comicSources = comics.sources;
    if (metadata || comicSources.length) translate();
  }, () => {});
  let details = $state(null); // Buch, dessen Angaben offen sind
  let everything = $state(false);
  let editing = $state(false);
  let picker = $state();
  async function favorite() {
    await (series.favorite ? api.delete : api.put)(`/series/${id}/favorite`);
    series.favorite = !series.favorite;
  }
  async function hide() {
    await (series.hidden ? api.delete : api.put)(`/series/${id}/hidden`);
    series.hidden = !series.hidden;
    toast(series.hidden ? t('Ausgeblendet. Du findest die Serie in der Bibliothek unter „Ausgeblendet“.') : t('Wieder eingeblendet.'));
  }
  const spans = (ranges) => ranges.map(([from, to]) => (from === to ? from : `${from}–${to}`)).join(', ');
  const single = (ranges) => ranges.length === 1 && ranges[0][0] === ranges[0][1];
  let original = $state(false); // Beschreibung auf Englisch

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
    if (started && !allRead && !confirm(t('Alle Bücher dieser Serie als gelesen markieren?'))) return;
    if (allRead && !confirm(t('Lesefortschritt der ganzen Serie zurücksetzen?'))) return;
    await api.put(`/series/${id}/read`, { completed: !allRead });
    await load();
  }
  async function keep(book) {
    if (offline.jobs[book.id] !== undefined || isSaved(book)) return removeBooks([book.id]);
    try {
      await saveBook(book);
      if (isSaved(book)) toast(t('{0} ist jetzt offline lesbar.', book.title));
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
  <div class="stack"><p>{error}</p><p><a href="#/library">{t('Zur Bibliothek')}</a></p></div>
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
          {#if series.comicvine_id || series.gcd_id}
            {[series.info.publisher, series.info.year, series.info.count && t('insgesamt {0} Hefte', series.info.count)].filter(Boolean).join(', ')}
            <a href={series.info.url} target="_blank" rel="noreferrer">{series.info.source ?? 'Comic Vine'}</a>
          {:else}
            {[...series.info.genres.map(tr), tr(series.info.status), series.info.volumes && t('insgesamt {0} Bände', series.info.volumes)].filter(Boolean).join(', ')}
            <a href={series.info.url} target="_blank" rel="noreferrer">AniList</a>
          {/if}
        </p>
      {/if}
      {#if series.summary || series.summary_de}
        {@const german = language() === 'de' && series.translated}
        <p class="summary" lang={german && original ? 'en' : undefined}>{language() === 'de' && !(german && original) ? series.summary_de : series.summary}</p>
        {#if german}
          <p class="muted">
            {#if !original}{t('Automatisch übersetzt.')}{/if}
            <button class="link" onclick={() => (original = !original)}>{original ? t('Übersetzung anzeigen') : t('Original anzeigen')}</button>
          </p>
        {/if}
      {/if}
      <div class="row">
        {#if current}
          <a class="button primary" href="#/read/{current.id}">
            {allRead ? t('Noch einmal lesen') : started ? t('Weiterlesen') : t('Lesen')}
          </a>
        {/if}
        <button onclick={markAll}>{allRead ? t('Fortschritt zurücksetzen') : t('Alles als gelesen markieren')}</button>
        <button onclick={favorite} aria-pressed={!!series.favorite}>{series.favorite ? t('★ Favorit') : t('☆ Zu Favoriten')}</button>
        <button onclick={() => picker.open()}>{t('Auf Leseliste')}</button>
        <button class="quiet" onclick={hide}>{series.hidden ? t('Wieder einblenden') : t('Ausblenden')}</button>
        {#if admin}<button class="quiet" onclick={() => (editing = !editing)} aria-expanded={editing}>{t('Bearbeiten')}</button>{/if}
      </div>
      {#if editing}
        <section class="panel stack" aria-label={t('Serie bearbeiten')}>
          <EditSeries {series} onchange={() => { editing = original = false; toast(t('Gespeichert.')); return load(); }} />
        </section>
        {#if metadata}<section class="panel stack" aria-label={t('AniList')}>
          <h2>{t('Von AniList übernehmen')}</h2>
          <p class="muted">{t('Von Hand geänderte Angaben bleiben dabei erhalten.')}</p>
          <Match {series} matched={!!series.anilist_id} onchange={() => { editing = false; translate(); return load(); }} />
        </section>{/if}
        {#if comicSources.length}<section class="panel stack" aria-label={t('Comicdaten')}>
          <h2>{t('Comicdaten übernehmen')}</h2>
          <ComicMatch {series} sources={comicSources} matched={!!(series.comicvine_id || series.gcd_id)} onchange={() => { editing = false; translate(); return load(); }} />
        </section>{/if}
        {#if series.books.length > 1}<section class="panel stack" aria-label={t('Angaben aller Bücher')}>
          <div class="row spread">
            <h2>{t('Angaben aller Bücher')}</h2>
            <button class="quiet" onclick={() => (everything = !everything)} aria-expanded={everything}>{everything ? t('Schließen') : t('Öffnen')}</button>
          </div>
          {#if everything}<BookTags series={id} onchange={load} />{/if}
        </section>{/if}
      {/if}
      {#if !series.books.every((b) => b.available)}
        <p class="away">{t('Die blassen Bücher liegen auf dem NAS und sind gerade nicht erreichbar. Lesbar sind sie, sobald es wieder an ist.')}</p>
      {/if}
      {#if Object.keys(series.gaps).length}
        {@const { volumes, chapters, numbers } = series.gaps}
        <p class="gaps">
          {#if volumes}<span>{single(volumes) ? t('Band {0} fehlt', spans(volumes)) : t('Es fehlen die Bände {0}', spans(volumes))}</span>{/if}
          {#if chapters}<span>{single(chapters) ? t('Kapitel {0} fehlt', spans(chapters)) : t('Es fehlen die Kapitel {0}', spans(chapters))}</span>{/if}
          {#if numbers}<span>{single(numbers) ? t('Nummer {0} fehlt', spans(numbers)) : t('Es fehlen die Nummern {0}', spans(numbers))}</span>{/if}
        </p>
      {/if}
      <ul class="list">
        {#each series.books as book (book.id)}
          <li>
            {#if book.error}
              <div class="book"><strong>{book.title}</strong><span class="error">{t('Nicht lesbar. {0}', tr(book.error))}</span></div>
            {:else}
              <a class={['book', { completed: book.completed, faded: !book.available && !isSaved(book) }]} href="#/read/{book.id}">
                <strong>{book.title}{#if book.fresh}{' '}<span class="fresh">{t('Neu')}</span>{/if}</strong>
                <span class="muted">
                  {#if isSaved(book)}{t('Offline gespeichert,{0}', ' ')}{/if}{#if !book.available}{isSaved(book) ? t('{0} Seiten', book.page_count) : t('Nicht erreichbar')}{:else if book.completed}{t('Gelesen, {0} Seiten', book.page_count)}
                  {:else if book.read_at}{t('Seite {0} von {1}', book.page + 1, book.page_count)}
                  {:else}{t('{0} Seiten', book.page_count)}{/if}
                </span>
              </a>
              <div class="actions">
                {#if admin || book.described}
                  <button class="quiet muted" onclick={() => (details = details === book.id ? null : book.id)} aria-expanded={details === book.id} aria-label={t('Angaben zu {0}', book.title)}>{t('Angaben')}</button>
                {/if}
                <button class="quiet muted" onclick={() => mark(book)} aria-label={t('{0} als {1} markieren', book.title, book.completed ? t('ungelesen') : t('gelesen'))}>
                  {t('Als {0} markieren', book.completed ? t('ungelesen') : t('gelesen'))}
                </button>
                {#if offline.supported}
                  {@const job = offline.jobs[book.id]}
                  <button class="quiet muted" onclick={() => keep(book)} disabled={!book.available && !isSaved(book)} aria-label="{book.title}: {job !== undefined ? t('Speichern abbrechen') : isSaved(book) ? t('Offline entfernen') : t('Offline speichern')}">
                    {job !== undefined ? t('Lädt … {0} %', Math.floor(job * 100)) : isSaved(book) ? t('Offline entfernen') : t('Offline speichern')}
                  </button>
                {/if}
              </div>
              {#if details === book.id}
                <div class="panel details">
                  {#if admin}<BookTags series={id} book={book.id} onchange={load} />{:else}<BookDetails id={book.id} />{/if}
                </div>
              {/if}
            {/if}
          </li>
        {/each}
      </ul>
    </div>
  </div>
{/if}

{#if series}<AddToList bind:this={picker} {series} />{/if}

<style>
  .link { min-height: 0; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-decoration: underline; }
  .layout { display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 36px; align-items: start; }
  .cover { width: 100%; border-radius: 4px; }
  .summary { max-width: 68ch; white-space: pre-line; }
  li { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
  .details { flex: 0 0 100%; min-width: 0; }
  .book { flex: 1 1 0; min-width: 0; display: grid; text-decoration: none; }
  a.book:hover strong { color: var(--accent); }
  .away { padding: 10px 14px; border-left: 3px solid var(--accent); background: var(--panel); }
  .gaps { display: grid; color: var(--muted); font-weight: 600; }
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

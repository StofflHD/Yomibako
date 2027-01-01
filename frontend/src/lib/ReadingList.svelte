<script>
  import { api, coverUrl } from './api.js';
  import { t } from './i18n.svelte.js';
  let { id } = $props();

  let list = $state(null);
  let error = $state('');
  const load = () => api.get(`/lists/${id}`).then((result) => (list = result), (e) => (error = e.message));
  load();

  const readable = $derived(list?.books.filter((book) => !book.error) ?? []);
  const current = $derived(
    readable.filter((b) => b.read_at && !b.completed).sort((a, b) => b.read_at - a.read_at)[0] ?? readable.find((b) => !b.completed) ?? readable[0],
  );
  const read = (book) => `#/read/${book.id}?list=${list.id}`;

  async function move(index, by) {
    const books = [...list.books];
    books.splice(index + by, 0, ...books.splice(index, 1));
    await apply(books, () => api.put(`/lists/${id}/books`, { ids: books.map((book) => book.id) }));
  }
  const remove = (book) => apply(list.books.filter((item) => item !== book), () => api.delete(`/lists/${id}/books/${book.id}`));
  /** Sofort anzeigen. Neu geladen wird nur im Fehlerfall, sonst überholt es den nächsten Klick. */
  async function apply(books, save) {
    list.books = books;
    try {
      await save();
    } catch (e) {
      await load();
      throw e;
    }
  }
  async function rename() {
    const name = prompt(t('Name der Liste'), list.name);
    if (!name?.trim()) return;
    await api.patch(`/lists/${id}`, { name: name.trim().slice(0, 100) });
    await load();
  }
  async function discard() {
    if (!confirm(t('Leseliste „{0}“ löschen? Die Bücher und dein Lesestand bleiben.', list.name))) return;
    await api.delete(`/lists/${id}`);
    location.replace('#/lists');
  }
</script>

<div class="stack page">
  <p><a href="#/lists">{t('Zu den Listen')}</a></p>
  {#if error}<p>{error}</p>
  {:else if list}
    <h1>{list.name}</h1>
    <div class="row">
      {#if current}<a class="button primary" href={read(current)}>{readable.some((b) => b.read_at) ? t('Weiterlesen') : t('Lesen')}</a>{/if}
      <button onclick={rename}>{t('Umbenennen')}</button>
      <button class="quiet danger" onclick={discard}>{t('Liste löschen')}</button>
    </div>
    {#if list.books.length}
      <ol class="list">
        {#each list.books as book, index (book.id)}
          <li>
            <a class={{ faded: !book.available }} href={read(book)}>
              <img src={coverUrl(book.id, book.version)} alt="" loading="lazy" width="48" height="72" />
              <span>
                <strong>{book.series_title}</strong>
                <span class="muted">{book.title}{book.completed ? ` · ${t('Gelesen')}` : book.read_at ? ` · ${t('Seite {0} von {1}', book.page + 1, book.page_count)}` : ''}</span>
              </span>
            </a>
            <div class="actions">
              <button class="quiet" disabled={index === 0} onclick={() => move(index, -1)} aria-label={t('{0}, {1} nach oben', book.series_title, book.title)}>↑</button>
              <button class="quiet" disabled={index === list.books.length - 1} onclick={() => move(index, 1)} aria-label={t('{0}, {1} nach unten', book.series_title, book.title)}>↓</button>
              <button class="quiet" onclick={() => remove(book)} aria-label={t('{0}, {1} entfernen', book.series_title, book.title)}>✕</button>
            </div>
          </li>
        {/each}
      </ol>
    {:else}<p class="muted">{t('Die Liste ist leer. Füge auf der Seite einer Serie Bände hinzu.')}</p>{/if}
  {/if}
</div>

<style>
  .page { max-width: 760px; }
  li { display: flex; align-items: center; gap: 8px; }
  a:not(.button) { text-decoration: none; }
  p a { text-decoration: underline !important; }
  li a { display: flex; flex: 1; gap: 14px; align-items: center; min-width: 0; }
  li a:hover strong { color: var(--accent); }
  li a > span { display: grid; min-width: 0; }
  img { flex: none; object-fit: cover; border-radius: 4px; background: var(--line); }
  .faded { opacity: 0.55; }
  .actions { display: flex; }
  .actions button { padding: 0; width: 40px; }
</style>

<script>
  import { t } from '../lib/i18n.svelte.js';
  import { api, pageUrl } from '../lib/api.js';

  let bookmarks = $state(null);
  api.get('/bookmarks').then((result) => (bookmarks = result));

  async function edit(mark) {
    const note = prompt(t('Notiz zum Lesezeichen'), mark.note);
    if (note === null) return;
    await api.patch(`/bookmarks/${mark.id}`, { note: note.slice(0, 500) });
    mark.note = note.trim().slice(0, 500);
  }
  async function remove(mark) {
    await api.delete(`/bookmarks/${mark.id}`);
    bookmarks = bookmarks.filter((m) => m.id !== mark.id);
  }
</script>

<div class="stack">
  <h1>{t('Lesezeichen')}</h1>
  {#if bookmarks?.length}
    <ul class="list">
      {#each bookmarks as mark (mark.id)}
        <li>
          <a href="#/read/{mark.book_id}?page={mark.page + 1}">
            <img src={pageUrl({ id: mark.book_id, version: mark.version }, mark.page)} alt="" loading="lazy" width="72" height="104" />
            <span>
              <strong>{mark.series_title}</strong>
              <span class="muted">{t('{0}, Seite {1}{2}', mark.title, mark.page + 1, mark.available ? '' : t(' (nicht erreichbar)'))}</span>
              {#if mark.note}<span>{mark.note}</span>{/if}
            </span>
          </a>
          <div class="row">
            <button onclick={() => edit(mark)}>{mark.note ? t('Notiz ändern') : t('Notiz hinzufügen')}</button>
            <button class="quiet danger" onclick={() => remove(mark)}>{t('Löschen')}</button>
          </div>
        </li>
      {/each}
    </ul>
  {:else if bookmarks}
    <p class="muted">{t('Noch keine Lesezeichen. Im Reader merkst du dir eine Seite mit „Merken“ oder der Taste B.')}</p>
  {/if}
</div>

<style>
  li { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }
  a { display: flex; gap: 16px; flex: 1 1 280px; align-items: center; text-decoration: none; }
  a > span { display: grid; min-width: 0; }
  a:hover strong { color: var(--accent); }
  img { object-fit: cover; border-radius: 4px; background: var(--line); flex: none; }
</style>

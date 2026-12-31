<script>
  // Favoriten und Übersicht der Leselisten, unter #/lists/<id> eine einzelne.
  import { api } from '../lib/api.js';
  import Grid from '../lib/Grid.svelte';
  import { t } from '../lib/i18n.svelte.js';
  import ReadingList from '../lib/ReadingList.svelte';
  import SeriesCover from '../lib/SeriesCover.svelte';
  import { app } from '../lib/state.svelte.js';

  const id = app.route.id;
  let favorites = $state(null);
  let lists = $state(null);
  let name = $state('');
  let error = $state('');

  const loadLists = () => api.get('/lists').then((result) => (lists = result));
  if (!id) {
    api.get('/series?status=favorites').then((result) => (favorites = result));
    loadLists();
  }
  async function create(event) {
    event.preventDefault();
    error = '';
    try {
      await api.post('/lists', { name });
      name = '';
      await loadLists();
    } catch (e) {
      error = e.message;
    }
  }
</script>

{#if id}
  <ReadingList {id} />
{:else if favorites && lists}
  <div class="stack sections">
    <section class="stack">
      <h1>{t('Favoriten')}</h1>
      {#if favorites.length}
        <Grid>{#each favorites as series (series.id)}<SeriesCover {series} />{/each}</Grid>
      {:else}<p class="muted">{t('Noch keine Favoriten. Tippe auf der Seite einer Serie auf „Zu Favoriten“.')}</p>{/if}
    </section>
    <section class="stack">
      <h1>{t('Leselisten')}</h1>
      <p class="muted">{t('Eine Leseliste reiht Bände aus beliebigen Serien auf. Beim Lesen geht es in ihrer Reihenfolge weiter.')}</p>
      {#if lists.length}
        <ul class="list panel">
          {#each lists as list (list.id)}
            <li class="row spread">
              <a href="#/lists/{list.id}"><strong>{list.name}</strong></a>
              <span class="muted">{t('{0} von {1} gelesen', list.read_count, list.book_count)}</span>
            </li>
          {/each}
        </ul>
      {/if}
      <form class="row" onsubmit={create}>
        <input bind:value={name} maxlength="100" placeholder={t('Name der Liste')} aria-label={t('Name der Liste')} required />
        <button>{t('Liste anlegen')}</button>
      </form>
      {#if error}<p class="error" role="alert">{error}</p>{/if}
    </section>
  </div>
{/if}

<style>
  .sections { gap: 48px; }
  form input { flex: 0 1 320px; }
  .panel { padding: 8px 20px; max-width: 760px; }
</style>

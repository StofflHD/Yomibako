<script>
  import { t } from './i18n.svelte.js';
  import { api } from './api.js';
  let data = $state(null);
  const load = () => api.get('/admin/metadata').then((result) => (data = result));
  load();
  async function toggle(event) {
    try {
      await api.put('/admin/metadata', { enabled: event.currentTarget.checked });
    } finally {
      await load();
    }
  }
</script>

{#if data}
  <section class="panel stack" aria-label={t('Metadaten')}>
    <h2>{t('Metadaten von AniList')}</h2>
    <label class="check"><input type="checkbox" checked={data.enabled} onchange={toggle} />{t('AniList verwenden')}</label>
    <p class="muted">{t('Holt Beschreibung, Autor, Genres und Cover. Beim Suchen erfährt AniList den Titel der Serie, sonst nichts. Gesucht wird nur, wenn du es anstößt; Serien in geschützten Ordnern sind ausgenommen. Die Beschreibungen sind meist englisch.')}</p>
    {#if data.enabled}
      {#if data.open.length}
        <div><a class="button" href="#/metadata">{data.open.length === 1 ? t('Eine Serie zuordnen') : t('{0} Serien zuordnen', data.open.length)}</a></div>
      {:else}<p>{t('Alle Serien sind bearbeitet.')}</p>{/if}
    {/if}
  </section>
{/if}

<style>
  .check { display: flex; align-items: center; gap: 8px; }
  .check input { flex: none; width: 18px; height: 18px; min-height: 0; margin: 0; }
</style>

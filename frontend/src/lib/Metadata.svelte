<script>
  import { t } from './i18n.svelte.js';
  import { api } from './api.js';
  import { translateMissing, translator } from './translator.svelte.js';
  let data = $state(null);
  const load = () => api.get('/admin/metadata').then((result) => (data = result));
  load().then(() => data.enabled && translateMissing());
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
    <p class="muted">{t('Holt Beschreibung, Autor, Genres und Cover. Beim Suchen erfährt AniList den Titel der Serie, sonst nichts. Gesucht wird nur, wenn du es anstößt; Serien in geschützten Ordnern sind ausgenommen. Die englischen Beschreibungen übersetzt dein Browser ins Deutsche.')}</p>
    {#if data.enabled}
      {#if data.open.length}
        <div><a class="button" href="#/metadata">{data.open.length === 1 ? t('Eine Serie zuordnen') : t('{0} Serien zuordnen', data.open.length)}</a></div>
      {:else}<p>{t('Alle Serien sind bearbeitet.')}</p>{/if}
      {#if translator.left}<p role="status">{t('Beschreibungen werden übersetzt, noch {0} …', translator.left)}</p>
      {:else if translator.error}<p class="error">{t('Die Beschreibungen ließen sich nicht übersetzen: {0}', translator.error)}</p>{/if}
    {/if}
  </section>
{/if}

<style>
  .check { display: flex; align-items: center; gap: 8px; }
  .check input { flex: none; width: 18px; height: 18px; min-height: 0; margin: 0; }
</style>

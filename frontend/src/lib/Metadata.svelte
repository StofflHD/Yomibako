<script>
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
  <section class="panel stack" aria-label="Metadaten">
    <h2>Metadaten von AniList</h2>
    <label class="check"><input type="checkbox" checked={data.enabled} onchange={toggle} />AniList verwenden</label>
    <p class="muted">Holt Beschreibung, Autor, Genres und Cover. Beim Suchen erfährt AniList den Titel der Serie, sonst nichts. Gesucht wird nur, wenn du es anstößt; Serien in geschützten Ordnern sind ausgenommen. Die Beschreibungen sind meist englisch.</p>
    {#if data.enabled}
      {#if data.open.length}
        <div><a class="button" href="#/metadata">{data.open.length === 1 ? 'Eine Serie zuordnen' : `${data.open.length} Serien zuordnen`}</a></div>
      {:else}<p>Alle Serien sind bearbeitet.</p>{/if}
    {/if}
  </section>
{/if}

<style>
  .check { display: flex; align-items: center; gap: 8px; }
  .check input { flex: none; width: 18px; height: 18px; min-height: 0; margin: 0; }
</style>

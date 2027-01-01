<script>
  import { api } from './api.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let data = $state(null);
  let key = $state('');
  let busy = $state(false);
  let error = $state('');
  const load = () => api.get('/admin/comicvine').then((result) => (data = result));
  load();
  async function save(value) {
    busy = true;
    error = '';
    try {
      await api.put('/admin/comicvine', { key: value });
      key = '';
      toast(t('Gespeichert.'));
      await load();
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }
</script>

{#if data}
  <section class="panel stack" aria-label={t('Comic Vine')}>
    <h2>{t('Comicdaten von Comic Vine')}</h2>
    <p class="muted">{t('AniList kennt fast nur Mangas. Für westliche Comics liefert Comic Vine Titel, Autoren, Zeichner, Figuren und Beschreibungen zu jedem Heft. Übertragen werden nur der Suchbegriff und dein Schlüssel; Serien in geschützten Ordnern sind ausgenommen.')}</p>
    {#if data.enabled}
      {#if data.open.length}
        <div><a class="button" href="#/comicvine">{data.open.length === 1 ? t('Einen Comic zuordnen') : t('{0} Comics zuordnen', data.open.length)}</a></div>
      {:else}<p>{t('Alle Comics sind bearbeitet.')}</p>{/if}
      <div><button class="quiet danger" onclick={() => save('')} disabled={busy}>{t('Schlüssel entfernen')}</button></div>
    {:else}
      <form class="stack" onsubmit={(event) => { event.preventDefault(); save(key); }}>
        <label>{t('API-Schlüssel')}<input bind:value={key} maxlength="200" autocomplete="off" spellcheck="false" required /></label>
        <p class="muted">{t('Kostenlos mit einem Konto bei Comic Vine:')} <a href="https://comicvine.gamespot.com/api/" target="_blank" rel="noreferrer">comicvine.gamespot.com/api</a></p>
        {#if error}<p class="error" role="alert">{error}</p>{/if}
        <div><button class="primary" disabled={busy}>{t('Prüfen und speichern')}</button></div>
      </form>
    {/if}
  </section>
{/if}

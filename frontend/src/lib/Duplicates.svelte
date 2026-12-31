<script>
  import { onDestroy } from 'svelte';
  import { api } from './api.js';
  import { locale, t, tr } from './i18n.svelte.js';
  let data = $state(null);
  let timer;
  let gone = false;
  async function load() {
    clearTimeout(timer);
    data = await api.get('/admin/duplicates');
    if (data.running && !gone) timer = setTimeout(load, 1000);
  }
  load();
  onDestroy(() => {
    gone = true;
    clearTimeout(timer);
  });
  async function search() {
    await api.post('/admin/duplicates');
    await load();
  }
  const size = (bytes) => (bytes === null ? '' : `, ${(bytes / 1e6).toLocaleString(locale(), { maximumFractionDigits: 1 })} MB`);
  const wasted = $derived(data?.identical.reduce((sum, files) => sum + files[0].size * (files.length - 1), 0));
  const date = (seconds) => new Date(seconds * 1000).toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short' });
</script>

{#snippet groups(list)}
  <ul class="list">
    {#each list as files (files[0].path)}
      <li>
        {#each files as file (file.path)}
          <p><code>{file.path}</code><span class="muted">{size(file.size)}{#if file.used}, {t('Lesestand vorhanden')}{/if}</span></p>
        {/each}
      </li>
    {/each}
  </ul>
{/snippet}

{#if data}
  <section class="panel stack" aria-label={t('Doppelte Dateien')}>
    <div class="row spread">
      <h2>{t('Doppelte Dateien')}</h2>
      <button onclick={search} disabled={data.running}>{data.running ? t('Suche läuft …') : t('Auf dem NAS suchen')}</button>
    </div>
    <p class="muted">{t('Yomibako zeigt sie nur an und löscht auf dem NAS nichts. Behalte beim Aufräumen die Datei, an der ein Lesestand hängt.')}</p>
    {#if data.running}<p role="status">{t('{0} von {1} Dateien verglichen', data.done, data.total)}</p>
    {:else if data.error}<p class="error">{tr(data.error)}</p>{/if}
    {#if data.finished_at && !data.running}
      <p class="muted">{t('Letzte Suche: {0}', date(data.finished_at))}</p>
      {#if data.identical.length}
        <h3>{t('Gleicher Inhalt')}</h3>
        <p>{t('Die überzähligen Kopien belegen {0} MB.', (wasted / 1e6).toLocaleString(locale(), { maximumFractionDigits: 0 }))}</p>
        {@render groups(data.identical)}
      {/if}
      {#if data.similar.length}
        <h3>{t('Gleicher Band, andere Datei')}</h3>
        {@render groups(data.similar)}
      {/if}
      {#if !data.identical.length && !data.similar.length}<p>{t('Nichts doppelt.')}</p>{/if}
    {/if}
  </section>
{/if}

<style>
  h3 { font-size: 1rem; }
  code { overflow-wrap: anywhere; }
  li p + p { margin-top: 6px; }
</style>

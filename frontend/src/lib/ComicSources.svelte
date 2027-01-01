<script>
  import { api } from './api.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let data = $state(null);
  let key = $state('');
  let account = $state({ username: '', password: '' });
  let busy = $state(false);
  let failed = $state({ source: '', message: '' });
  const load = () => api.get('/admin/comics').then((result) => (data = result));
  load();
  const on = (source) => data.sources.includes(source);
  async function save(source, values) {
    busy = true;
    failed = { source: '', message: '' };
    try {
      await api.put(`/admin/comics/${source}`, values);
      key = '';
      account = { username: '', password: '' };
      toast(t('Gespeichert.'));
    } catch (e) {
      failed = { source, message: e.message };
    }
    await load();
    busy = false;
  }
</script>

{#snippet problem(source)}{#if failed.source === source}<p class="error" role="alert">{failed.message}</p>{/if}{/snippet}

{#if data}
  <section class="panel stack" aria-label={t('Comicdaten')}>
    <h2>{t('Comicdaten')}</h2>
    <p class="muted">{t('AniList kennt fast nur Mangas. Für Comics gibt es zwei weitere Quellen. Übertragen werden nur der Suchbegriff und dein Zugang; Serien in geschützten Ordnern sind ausgenommen.')}</p>
    {#if data.sources.length}
      {#if data.open.length}
        <div><a class="button" href="#/comics">{data.open.length === 1 ? t('Einen Comic zuordnen') : t('{0} Comics zuordnen', data.open.length)}</a></div>
      {:else}<p>{t('Alle Comics sind bearbeitet.')}</p>{/if}
    {/if}

    <label class="check"><input type="checkbox" checked={on('gcd')} disabled={busy} onchange={(event) => save('gcd', { enabled: event.currentTarget.checked })} />{t('Grand Comics Database verwenden')}</label>
    <p class="muted">{t('Kennt auch deutsche Ausgaben, etwa Asterix, Die Schlümpfe oder Lustiges Taschenbuch. Titel und Cover sind meist vorhanden, Autoren und Inhalt nicht immer.')}</p>
    {#if on('gcd')}
      {#if data.gcd_account}
        <p>{t('Mit Konto angemeldet: 2000 Abfragen am Tag.')}</p>
      {:else}
        <details>
          <summary>{t('Konto eintragen für mehr Abfragen')}</summary>
          <form class="stack" onsubmit={(event) => { event.preventDefault(); save('gcd', { enabled: true, ...account }); }}>
            <p class="muted">{t('Ohne Konto sind 30 Abfragen in der Stunde erlaubt, mit einem kostenlosen Konto 2000 am Tag. Jedes Heft braucht eine. Yomibako speichert nur ein Zugangstoken, nicht dein Passwort.')} <a href="https://www.comics.org/accounts/register/" target="_blank" rel="noreferrer">comics.org</a></p>
            <label>{t('Benutzername bei der Grand Comics Database')}<input bind:value={account.username} maxlength="200" autocomplete="off" spellcheck="false" required /></label>
            <label>{t('Passwort bei der Grand Comics Database')}<input type="password" bind:value={account.password} maxlength="200" autocomplete="off" required /></label>
            <div><button class="primary" disabled={busy}>{t('Konto verbinden')}</button></div>
          </form>
        </details>
      {/if}
    {/if}
    {@render problem('gcd')}

    <h3>{t('Comic Vine')}</h3>
    <p class="muted">{t('Vor allem US-Comics, mit Autoren, Figuren und englischen Beschreibungen zu jedem Heft. Braucht einen kostenlosen Schlüssel.')}</p>
    {#if on('comicvine')}
      <div><button class="quiet danger" onclick={() => save('comicvine', { key: '' })} disabled={busy}>{t('Schlüssel entfernen')}</button></div>
    {:else}
      <form class="stack" onsubmit={(event) => { event.preventDefault(); save('comicvine', { key }); }}>
        <label>{t('API-Schlüssel')}<input bind:value={key} maxlength="200" autocomplete="off" spellcheck="false" required /></label>
        <p class="muted">{t('Kostenlos mit einem Konto bei Comic Vine:')} <a href="https://comicvine.gamespot.com/api/" target="_blank" rel="noreferrer">comicvine.gamespot.com/api</a></p>
        <div><button class="primary" disabled={busy}>{t('Prüfen und speichern')}</button></div>
      </form>
    {/if}
    {@render problem('comicvine')}
  </section>
{/if}

<style>
  h3 { font-size: 1rem; }
  summary { cursor: pointer; font-weight: 600; }
  details[open] > form { margin-top: 12px; }
  .check { display: flex; align-items: center; gap: 8px; color: var(--ink); font-size: 1rem; }
  .check input { flex: none; width: 18px; height: 18px; min-height: 0; margin: 0; }
</style>

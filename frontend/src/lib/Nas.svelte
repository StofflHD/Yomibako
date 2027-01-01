<script>
  // Woher die Mangas kommen: eingehängter Ordner oder direkt eine Freigabe per SMB oder NFS.
  import { api } from './api.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let { onchange } = $props();

  let form = $state(null);
  let saved = $state(null);
  let password = $state('');
  let folders = $state(null); // Auswahl, solange sie offen ist
  let busy = $state(false);
  let error = $state('');

  async function load() {
    saved = await api.get('/admin/nas');
    const { enabled, kind, server, share, folder, username } = saved;
    form = { source: enabled ? kind : 'mount', server, share, folder, username };
    password = '';
    folders = null;
  }
  load();

  const nfs = $derived(form?.source === 'nfs');
  const place = () => {
    const { source, ...rest } = form;
    const keep = !password && saved.password && form.username.trim();
    return { ...rest, enabled: source !== 'mount', kind: nfs ? 'nfs' : 'smb', password: keep ? null : password };
  };
  /** Freigabe und Konto sehen bei SMB und NFS verschieden aus. */
  function change() {
    const same = saved.kind === form.source;
    form.share = same ? saved.share : '';
    form.username = same ? saved.username : '';
    form.folder = same ? saved.folder : '';
    folders = null;
    error = '';
  }

  async function run(action) {
    busy = true;
    error = '';
    try {
      await action();
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }
  function save(event) {
    event.preventDefault();
    run(async () => {
      await api.put('/admin/nas', place());
      toast(form.source !== 'mount' ? t('Verbunden. Die Mangas werden eingelesen.') : t('Gespeichert.'));
      await load();
      onchange();
    });
  }
  const browse = (folder) => run(async () => {
    folders = await api.post('/admin/nas/folders', { ...place(), folder });
    form.folder = folder;
  });
  /** Eingefügte Pfade wie \\nas\manga\Serien, smb://nas/manga oder nas:/volume1/manga aufteilen. */
  function split() {
    if (nfs) {
      const path = form.server.trim().match(/^(?:nfs:\/\/)?([^\/:]+(?::\d+)?):?(\/.+)$/i);
      if (path) [, form.server, form.share] = path;
      return;
    }
    const match = form.server.trim().match(/^(?:smb:)?[\\/]*([^\\/]+)[\\/]+([^\\/]+)[\\/]*(.*)$/i);
    if (match) [, form.server, form.share, form.folder] = match;
  }
  const up = (folder) => folder.split('/').slice(0, -1).join('/');
</script>

{#if form}
  <section class="panel stack" aria-label={t('NAS')}>
    <h2>{t('NAS')}</h2>
    <form class="stack" onsubmit={save}>
      <div class="choice" role="radiogroup" aria-label={t('Quelle der Mangas')}>
        <label><input type="radio" bind:group={form.source} value="mount" /> <span>{t('Eingehängter Ordner')} <code>{saved.media_dir}</code></span></label>
        <label><input type="radio" bind:group={form.source} value="smb" onchange={change} /> <span>{t('Freigabe im Netzwerk (SMB)')}</span></label>
        <label><input type="radio" bind:group={form.source} value="nfs" onchange={change} /> <span>{t('Freigabe im Netzwerk (NFS)')}</span></label>
      </div>
      {#if form.source !== 'mount'}
        <p class="muted">{t('Yomibako liest die Freigabe selbst und nur lesend. Der Container muss dafür nichts einhängen.')}</p>
        {#if nfs}<p class="muted">{t('Trage am NAS die IP-Adresse des Containers in den NFS-Regeln der Freigabe ein. Lesen genügt.')}</p>{/if}
        <div class="fields">
          <label>{t('Adresse des NAS')}<input bind:value={form.server} onchange={split} placeholder="192.168.1.20" autocapitalize="none" autocomplete="off" required /></label>
          <label>{t('Freigabe')}<input bind:value={form.share} placeholder={nfs ? '/volume1/manga' : 'manga'} autocapitalize="none" autocomplete="off" required /></label>
          {#if nfs}
            <label>{t('Benutzer-ID am NAS')}<input bind:value={form.username} inputmode="numeric" autocomplete="off" placeholder={t('meist leer')} /></label>
          {:else}
            <label>{t('Benutzername am NAS')}<input bind:value={form.username} autocapitalize="none" autocomplete="off" placeholder={t('leer = Gast')} /></label>
            <label>{t('Passwort am NAS')}<input type="password" bind:value={password} autocomplete="new-password" placeholder={saved.password ? t('unverändert') : ''} /></label>
          {/if}
        </div>
        <label>{t('Ordner in der Freigabe')}
          <span class="folder">
            <input bind:value={form.folder} placeholder={t('leer = ganze Freigabe')} autocapitalize="none" autocomplete="off" />
            <button type="button" onclick={() => (folders ? (folders = null) : browse(form.folder))} disabled={busy || !form.server || !form.share}>{folders ? t('Schließen') : t('Durchsuchen')}</button>
          </span>
        </label>
        {#if folders}
          <ul class="browser" aria-label={t('Ordner auf dem NAS')}>
            {#if form.folder}<li><button type="button" class="quiet" disabled={busy} onclick={() => browse(up(form.folder))}>{t('Eine Ebene höher')}</button></li>{/if}
            {#each folders as name (name)}
              <li><button type="button" class="quiet" disabled={busy} onclick={() => browse(form.folder ? `${form.folder}/${name}` : name)}>{name}</button></li>
            {:else}
              <li class="muted">{t('Hier gibt es keine weiteren Ordner.')}</li>
            {/each}
          </ul>
        {/if}
      {/if}
      {#if error}<p class="error" role="alert">{error}</p>{/if}
      <div class="row">
        <button class="primary" disabled={busy}>{busy ? t('Verbinde …') : form.source !== 'mount' ? t('Verbinden und speichern') : t('Speichern')}</button>
      </div>
    </form>
  </section>
{/if}

<style>
  .choice { display: grid; gap: 4px; }
  .choice label { display: flex; align-items: center; gap: 10px; min-height: 42px; color: var(--ink); font-size: 1rem; }
  .choice input { min-height: 0; width: 18px; height: 18px; flex: none; }
  .fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; }
  .fields input { width: 100%; }
  .folder { display: flex; gap: 10px; }
  .folder input { flex: 1; }
  .folder button { color: var(--ink); font-size: 1rem; }
  .browser { list-style: none; margin: 0; padding: 6px; max-height: 280px; overflow: auto; border: 1px solid var(--line); border-radius: 6px; }
  .browser button { width: 100%; justify-content: flex-start; text-align: left; overflow-wrap: anywhere; }
  .browser li.muted { padding: 10px 14px; }
</style>

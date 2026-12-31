<script>
  import { locale, t, tr } from './i18n.svelte.js';
  import { api, loadUser } from './api.js';
  import { toast } from './state.svelte.js';

  let data = $state(null);
  let busy = $state(false);
  let error = $state('');
  let picker = $state();
  const load = () => api.get('/admin/backups').then((result) => (data = result));
  load();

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
  const create = () => run(async () => {
    await api.post('/admin/backups');
    toast(t('Sicherung angelegt.'));
    await load();
  });

  const question = (what) =>
    t('{0} wiederherstellen? Alle Lesestände, Lesezeichen und Konten werden durch den Stand der Sicherung ersetzt. ', what) +
    t('Der jetzige Stand wird vorher gesichert. Danach musst du dich neu anmelden.');
  async function restored() {
    toast(t('Wiederhergestellt. Bitte melde dich neu an.'));
    await loadUser();
  }
  function restore(backup) {
    if (!confirm(question(t('Sicherung vom {0}', date(backup.created_at))))) return;
    run(async () => {
      await api.post(`/admin/backups/${backup.name}/restore`);
      await restored();
    });
  }
  function upload(event) {
    const [file] = event.currentTarget.files;
    event.currentTarget.value = '';
    if (!file || !confirm(question(`„${file.name}“`))) return;
    run(async () => {
      const response = await fetch('/api/admin/backups/restore', { method: 'POST', headers: { 'X-Yomibako': '1' }, body: file });
      if (!response.ok) throw new Error(tr((await response.json().catch(() => null))?.detail) ?? t('Das hat nicht geklappt.'));
      await restored();
    });
  }

  const kinds = { auto: t('Automatisch'), manuell: t('Von Hand'), vorher: t('Vor einer Wiederherstellung') };
  const date = (seconds) => new Date(seconds * 1000).toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short' });
  const size = (bytes) => (bytes >= 1e6 ? `${(bytes / 1e6).toLocaleString(locale(), { maximumFractionDigits: 1 })} MB` : `${Math.ceil(bytes / 1e3)} KB`);
</script>

{#snippet entry(backup)}
  <li class="row spread">
    <div>
      <strong>{date(backup.created_at)}</strong>
      <p class="muted">{kinds[backup.kind]}, {size(backup.size)}</p>
    </div>
    <div class="row">
      <a class="button" href="/api/admin/backups/{backup.name}" download={backup.name} aria-label={t('Sicherung vom {0} herunterladen', date(backup.created_at))}>{t('Herunterladen')}</a>
      <button class="quiet" disabled={busy} onclick={() => restore(backup)}>{t('Wiederherstellen')}</button>
    </div>
  </li>
{/snippet}

{#if data}
  <section class="panel stack" aria-label={t('Sicherung')}>
    <div class="row spread">
      <h2>{t('Sicherung')}</h2>
      <button onclick={create} disabled={busy}>{t('Jetzt sichern')}</button>
    </div>
    <p>{t('Lesestände, Lesezeichen und Konten werden täglich gesichert. Hochgeladene Bücher sind nicht enthalten.')}</p>
    {#if data.copy_dir}
      <p class="muted">{t('Kopie in')} <code>{data.copy_dir}</code>{data.copied_at ? t(', zuletzt abgeglichen {0}', date(data.copied_at)) : ''}</p>
    {:else}
      <p class="muted">{t('Die Sicherungen liegen nur in diesem Container. Lade ab und zu eine herunter oder richte einen zweiten Ort ein (')}<code>YOMIBAKO_BACKUP_COPY_DIR</code>{t(', siehe README).')}</p>
    {/if}
    {#if data.error}<p class="error">{t('Die letzte Sicherung oder Kopie ist fehlgeschlagen: {0}', tr(data.error))}</p>{/if}
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    {#if data.backups.length}<ul class="list">{#each data.backups.slice(0, 3) as backup (backup.name)}{@render entry(backup)}{/each}</ul>{/if}
    {#if data.backups.length > 3}
      <details>
        <summary>{t('{0} ältere', data.backups.length - 3)}</summary>
        <ul class="list">{#each data.backups.slice(3) as backup (backup.name)}{@render entry(backup)}{/each}</ul>
      </details>
    {/if}
    <div>
      <button disabled={busy} onclick={() => picker.click()}>{t('Aus Datei wiederherstellen')}</button>
      <input bind:this={picker} hidden type="file" accept=".gz,.db" aria-label={t('Sicherungsdatei')} onchange={upload} />
    </div>
  </section>
{/if}

<style>
  code { overflow-wrap: anywhere; }
  summary { cursor: pointer; font-weight: 600; }
</style>

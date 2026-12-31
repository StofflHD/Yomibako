<script>
  import { api } from './api.js';
  import { app, toast } from './state.svelte.js';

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
    toast('Sicherung angelegt.');
    await load();
  });

  const question = (what) =>
    `${what} wiederherstellen? Alle Lesestände, Lesezeichen und Konten werden durch den Stand der Sicherung ersetzt. ` +
    'Der jetzige Stand wird vorher gesichert. Danach musst du dich neu anmelden.';
  async function restored() {
    toast('Wiederhergestellt. Bitte melde dich neu an.');
    app.user = await api.get('/me');
  }
  function restore(backup) {
    if (!confirm(question(`Sicherung vom ${date(backup.created_at)}`))) return;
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
      if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail ?? 'Das hat nicht geklappt.');
      await restored();
    });
  }

  const kinds = { auto: 'Automatisch', manuell: 'Von Hand', vorher: 'Vor einer Wiederherstellung' };
  const date = (seconds) => new Date(seconds * 1000).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });
  const size = (bytes) => (bytes >= 1e6 ? `${(bytes / 1e6).toLocaleString('de-DE', { maximumFractionDigits: 1 })} MB` : `${Math.ceil(bytes / 1e3)} KB`);
</script>

{#snippet entry(backup)}
  <li class="row spread">
    <div>
      <strong>{date(backup.created_at)}</strong>
      <p class="muted">{kinds[backup.kind]}, {size(backup.size)}</p>
    </div>
    <div class="row">
      <a class="button" href="/api/admin/backups/{backup.name}" download={backup.name} aria-label="Sicherung vom {date(backup.created_at)} herunterladen">Herunterladen</a>
      <button class="quiet" disabled={busy} onclick={() => restore(backup)}>Wiederherstellen</button>
    </div>
  </li>
{/snippet}

{#if data}
  <section class="panel stack" aria-label="Sicherung">
    <div class="row spread">
      <h2>Sicherung</h2>
      <button onclick={create} disabled={busy}>Jetzt sichern</button>
    </div>
    <p>Lesestände, Lesezeichen und Konten werden täglich gesichert. Hochgeladene Bücher sind nicht enthalten.</p>
    {#if data.copy_dir}
      <p class="muted">Kopie in <code>{data.copy_dir}</code>{data.copied_at ? `, zuletzt abgeglichen ${date(data.copied_at)}` : ''}</p>
    {:else}
      <p class="muted">Die Sicherungen liegen nur in diesem Container. Lade ab und zu eine herunter oder richte einen zweiten Ort ein (<code>YOMIBAKO_BACKUP_COPY_DIR</code>, siehe README).</p>
    {/if}
    {#if data.error}<p class="error">Die letzte Sicherung oder Kopie ist fehlgeschlagen: {data.error}</p>{/if}
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    {#if data.backups.length}<ul class="list">{#each data.backups.slice(0, 3) as backup (backup.name)}{@render entry(backup)}{/each}</ul>{/if}
    {#if data.backups.length > 3}
      <details>
        <summary>{data.backups.length - 3} ältere</summary>
        <ul class="list">{#each data.backups.slice(3) as backup (backup.name)}{@render entry(backup)}{/each}</ul>
      </details>
    {/if}
    <div>
      <button disabled={busy} onclick={() => picker.click()}>Aus Datei wiederherstellen</button>
      <input bind:this={picker} hidden type="file" accept=".gz,.db" aria-label="Sicherungsdatei" onchange={upload} />
    </div>
  </section>
{/if}

<style>
  code { overflow-wrap: anywhere; }
  summary { cursor: pointer; font-weight: 600; }
</style>

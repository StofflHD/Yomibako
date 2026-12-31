<script>
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api.js';
  import Access from '../lib/Access.svelte';
  import Backups from '../lib/Backups.svelte';
  import Metadata from '../lib/Metadata.svelte';
  import { app, toast } from '../lib/state.svelte.js';

  let users = $state([]);
  let scan = $state(null);
  let form = $state({ username: '', password: '', role: 'reader' });
  let error = $state('');
  let timer;

  const loadUsers = () => api.get('/admin/users').then((result) => (users = result));
  async function loadScan() {
    clearTimeout(timer);
    scan = await api.get('/admin/scan');
    if (scan.running) timer = setTimeout(loadScan, 1000);
  }
  loadUsers();
  loadScan();
  onDestroy(() => clearTimeout(timer));

  async function startScan() {
    await api.post('/admin/scan');
    await loadScan();
  }
  async function purge() {
    const ids = scan.missing.map((book) => book.id);
    const what = ids.length === 1 ? 'einen Eintrag' : `${ids.length} Einträge`;
    if (!confirm(`${what[0].toUpperCase()}${what.slice(1)} endgültig entfernen? Lesefortschritt und Lesezeichen dieser Bücher gehen bei allen verloren.`)) return;
    await api.post('/admin/missing/delete', { ids });
    await loadScan();
  }
  async function add(event) {
    event.preventDefault();
    error = '';
    try {
      await api.post('/admin/users', form);
      toast(`${form.username} wurde angelegt.`);
      form = { username: '', password: '', role: 'reader' };
      await loadUsers();
    } catch (e) {
      error = e.message;
    }
  }
  async function resetPassword(user) {
    const password = prompt(`Neues Passwort für ${user.username} (mindestens 8 Zeichen)`);
    if (!password) return;
    await api.patch(`/admin/users/${user.id}`, { password });
    toast(`Passwort für ${user.username} geändert.`);
  }
  async function setRole(user, role) {
    try {
      await api.patch(`/admin/users/${user.id}`, { role });
    } finally {
      await loadUsers();
    }
  }
  async function remove(user) {
    if (!confirm(`${user.username} mit Lesefortschritt und Lesezeichen endgültig löschen?`)) return;
    await api.delete(`/admin/users/${user.id}`);
    await loadUsers();
  }
  const date = (seconds) => new Date(seconds * 1000).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });
</script>

<div class="stack page">
  <h1>Verwaltung</h1>

  {#if scan}
    <section class="panel stack">
      <div class="row spread">
        <h2>Bibliothek</h2>
        <button onclick={startScan} disabled={scan.running}>{scan.running ? 'Scan läuft …' : 'Jetzt scannen'}</button>
      </div>
      <p>Medienordner: <code>{scan.media_dir}</code><br />Lokaler Ordner: <code>{scan.upload_dir}</code> (<a href="#/files">Dateien verwalten</a>)</p>
      {#if scan.error}<p class="error" role="alert">{scan.error}</p>
      {:else if !scan.media_online}<p class="error">Der Medienordner ist gerade leer oder nicht erreichbar.</p>{/if}
      {#if scan.result && scan.finished_at}
        <p class="muted">
          Letzter Scan: {date(scan.finished_at)}. {scan.result.total} Bücher gefunden,
          {scan.result.added} neu, {scan.result.changed} geändert, {scan.result.removed} entfernt.
        </p>
      {/if}
      {#if scan.result?.unreadable.length}
        <div>
          <p class="error">Diese Ordner darf Yomibako nicht lesen. Prüfe die Dateirechte:</p>
          <ul class="list">{#each scan.result.unreadable as path (path)}<li><code>{path}</code></li>{/each}</ul>
        </div>
      {/if}
      {#if scan.broken.length}
        <div>
          <p class="error">Nicht lesbare Bücher:</p>
          <ul class="list">{#each scan.broken as book (book.path)}<li><code>{book.path}</code><p class="muted">{book.error}</p></li>{/each}</ul>
        </div>
      {/if}
      {#if scan.missing.length}
        <details>
          <summary>{scan.missing.length === 1 ? 'Ein verschwundenes Buch' : `${scan.missing.length} verschwundene Bücher`}</summary>
          <p class="muted">Diese Dateien gibt es nicht mehr. Der Lesestand bleibt gespeichert, falls sie zurückkommen. Sind sie endgültig weg, kannst du hier aufräumen.</p>
          <ul class="list missing">{#each scan.missing as book (book.id)}<li><code>{book.path}</code></li>{/each}</ul>
          <button class="danger" onclick={purge}>Einträge entfernen</button>
        </details>
      {/if}
      <p class="muted">Yomibako {scan.version}</p>
    </section>

    {#if scan.untrusted_proxy}
      <section class="panel stack">
        <h2>Reverse Proxy eintragen</h2>
        <p>Du greifst über den Proxy {scan.untrusted_proxy} zu, aber Yomibako vertraut ihm noch nicht. Führe im Container aus:</p>
        <code class="command">sed -i 's/^YOMIBAKO_TRUSTED_PROXIES=.*/YOMIBAKO_TRUSTED_PROXIES={scan.untrusted_proxy}/' /etc/yomibako.env && systemctl restart yomibako</code>
      </section>
    {/if}
  {/if}

  <Access {users} />

  <section class="panel">
    <h2>Benutzer</h2>
    <p class="muted">Ein Konto brauchst du für die Verwaltung, für geschützte Ordner und für denselben Lesestand auf mehreren Geräten.</p>
    <ul class="list">
      {#each users as user (user.id)}
        <li class="row spread">
          <div>
            <strong>{user.username}</strong>
            <p class="muted">{user.last_seen ? `Zuletzt aktiv: ${date(user.last_seen)}` : 'Nicht angemeldet'}</p>
          </div>
          {#if user.id === app.user.id}
            <span class="muted">Das bist du</span>
          {:else}
            <div class="row">
              <select aria-label="Rolle von {user.username}" value={user.role} onchange={(e) => setRole(user, e.currentTarget.value)}>
                <option value="reader">Leser</option>
                <option value="admin">Admin</option>
              </select>
              <button onclick={() => resetPassword(user)}>Neues Passwort</button>
              <button class="quiet danger" onclick={() => remove(user)}>Löschen</button>
            </div>
          {/if}
        </li>
      {/each}
    </ul>
  </section>

  <form class="panel stack" onsubmit={add}>
    <h2>Benutzer anlegen</h2>
    <label>Benutzername<input bind:value={form.username} maxlength="32" autocomplete="off" required /></label>
    <label>Passwort (mindestens 8 Zeichen)<input type="password" bind:value={form.password} minlength="8" autocomplete="new-password" required /></label>
    <label>Rolle
      <select bind:value={form.role}><option value="reader">Leser</option><option value="admin">Admin</option></select>
    </label>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <button class="primary">Benutzer anlegen</button>
  </form>

  <Metadata />

  <Backups />
</div>

<style>
  .page { max-width: 760px; }
  code { overflow-wrap: anywhere; }
  .command { padding: 12px; border-radius: 6px; background: var(--paper); user-select: all; }
  summary { cursor: pointer; font-weight: 600; }
  details[open] > * + * { margin-top: 12px; }
  .missing { max-height: 40vh; overflow: auto; }
</style>

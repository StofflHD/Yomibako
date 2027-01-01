<script>
  import { locale, t, tr } from '../lib/i18n.svelte.js';
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api.js';
  import Access from '../lib/Access.svelte';
  import Backups from '../lib/Backups.svelte';
  import Duplicates from '../lib/Duplicates.svelte';
  import Nas from '../lib/Nas.svelte';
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
    const what = ids.length === 1 ? t('einen Eintrag') : t('{0} Einträge', ids.length);
    if (!confirm(t('{0}{1} endgültig entfernen? Lesefortschritt und Lesezeichen dieser Bücher gehen bei allen verloren.', what[0].toUpperCase(), what.slice(1)))) return;
    await api.post('/admin/missing/delete', { ids });
    await loadScan();
  }
  async function add(event) {
    event.preventDefault();
    error = '';
    try {
      await api.post('/admin/users', form);
      toast(t('{0} wurde angelegt.', form.username));
      form = { username: '', password: '', role: 'reader' };
      await loadUsers();
    } catch (e) {
      error = e.message;
    }
  }
  async function resetPassword(user) {
    const password = prompt(t('Neues Passwort für {0} (mindestens 8 Zeichen)', user.username));
    if (!password) return;
    await api.patch(`/admin/users/${user.id}`, { password });
    toast(t('Passwort für {0} geändert.', user.username));
  }
  async function setRole(user, role) {
    try {
      await api.patch(`/admin/users/${user.id}`, { role });
    } finally {
      await loadUsers();
    }
  }
  async function remove(user) {
    if (!confirm(t('{0} mit Lesefortschritt und Lesezeichen endgültig löschen?', user.username))) return;
    await api.delete(`/admin/users/${user.id}`);
    await loadUsers();
  }
  const date = (seconds) => new Date(seconds * 1000).toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short' });
</script>

<div class="stack page">
  <h1>{t('Verwaltung')}</h1>

  {#if scan}
    <section class="panel stack">
      <div class="row spread">
        <h2>{t('Bibliothek')}</h2>
        <button onclick={startScan} disabled={scan.running}>{scan.running ? t('Scan läuft …') : t('Jetzt scannen')}</button>
      </div>
      <p>{t('Medienordner:')} <code>{scan.media_dir}</code><br />{t('Lokaler Ordner:')} <code>{scan.upload_dir}</code> (<a href="#/files">{t('Dateien verwalten')}</a>)</p>
      {#if scan.error}<p class="error" role="alert">{tr(scan.error)}</p>
      {:else if !scan.media_online}<p class="error">{t('Der Medienordner ist gerade leer oder nicht erreichbar.')}</p>{/if}
      {#if scan.result && scan.finished_at}
        <p class="muted">
          {t('Letzter Scan: {0}. {1} Bücher gefunden, {2} neu, {3} geändert, {4} entfernt.', date(scan.finished_at), scan.result.total, scan.result.added, scan.result.changed, scan.result.removed)}
        </p>
      {/if}
      {#if scan.result?.unreadable.length}
        <div>
          <p class="error">{t('Diese Ordner darf Yomibako nicht lesen. Prüfe die Dateirechte:')}</p>
          <ul class="list">{#each scan.result.unreadable as path (path)}<li><code>{path}</code></li>{/each}</ul>
        </div>
      {/if}
      {#if scan.broken.length}
        <div>
          <p class="error">{t('Nicht lesbare Bücher:')}</p>
          <ul class="list">{#each scan.broken as book (book.path)}<li><code>{book.path}</code><p class="muted">{tr(book.error)}</p></li>{/each}</ul>
        </div>
      {/if}
      {#if scan.missing.length}
        <details>
          <summary>{scan.missing.length === 1 ? t('Ein verschwundenes Buch') : t('{0} verschwundene Bücher', scan.missing.length)}</summary>
          <p class="muted">{t('Diese Dateien gibt es nicht mehr. Der Lesestand bleibt gespeichert, falls sie zurückkommen. Sind sie endgültig weg, kannst du hier aufräumen.')}</p>
          <ul class="list missing">{#each scan.missing as book (book.id)}<li><code>{book.path}</code></li>{/each}</ul>
          <button class="danger" onclick={purge}>{t('Einträge entfernen')}</button>
        </details>
      {/if}
      <p class="muted">Yomibako {scan.version}</p>
    </section>

    <Nas onchange={loadScan} />

    {#if scan.untrusted_proxy}
      <section class="panel stack">
        <h2>{t('Reverse Proxy eintragen')}</h2>
        <p>{t('Du greifst über den Proxy {0} zu, aber Yomibako vertraut ihm noch nicht. Führe im Container aus:', scan.untrusted_proxy)}</p>
        <code class="command">sed -i 's/^YOMIBAKO_TRUSTED_PROXIES=.*/YOMIBAKO_TRUSTED_PROXIES={scan.untrusted_proxy}/' /etc/yomibako.env && systemctl restart yomibako</code>
      </section>
    {/if}
  {/if}

  <Access {users} />

  <section class="panel">
    <h2>{t('Benutzer')}</h2>
    <p class="muted">{t('Ein Konto brauchst du für die Verwaltung, für geschützte Ordner und für denselben Lesestand auf mehreren Geräten.')}</p>
    <ul class="list">
      {#each users as user (user.id)}
        <li class="row spread">
          <div>
            <strong>{user.username}</strong>
            <p class="muted">{user.last_seen ? t('Zuletzt aktiv: {0}', date(user.last_seen)) : t('Nicht angemeldet')}</p>
          </div>
          {#if user.id === app.user.id}
            <span class="muted">{t('Das bist du')}</span>
          {:else}
            <div class="row">
              <select aria-label={t('Rolle von {0}', user.username)} value={user.role} onchange={(e) => setRole(user, e.currentTarget.value)}>
                <option value="reader">{t('Leser')}</option>
                <option value="admin">{t('Admin')}</option>
              </select>
              <button onclick={() => resetPassword(user)}>{t('Neues Passwort')}</button>
              <button class="quiet danger" onclick={() => remove(user)}>{t('Löschen')}</button>
            </div>
          {/if}
        </li>
      {/each}
    </ul>
  </section>

  <form class="panel stack" onsubmit={add}>
    <h2>{t('Benutzer anlegen')}</h2>
    <label>{t('Benutzername')}<input bind:value={form.username} maxlength="32" autocomplete="off" required /></label>
    <label>{t('Passwort (mindestens 8 Zeichen)')}<input type="password" bind:value={form.password} minlength="8" autocomplete="new-password" required /></label>
    <label>{t('Rolle')}
      <select bind:value={form.role}><option value="reader">{t('Leser')}</option><option value="admin">{t('Admin')}</option></select>
    </label>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <button class="primary">{t('Benutzer anlegen')}</button>
  </form>

  <Metadata />

  <Duplicates />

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

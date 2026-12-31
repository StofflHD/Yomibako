<script>
  import { api, loadUser, refreshBrowser } from '../lib/api.js';
  import { clearDevice, offline } from '../lib/offline.svelte.js';
  import TakeOver from '../lib/TakeOver.svelte';
  import { app, toast } from '../lib/state.svelte.js';
  import { applyTheme, getTheme } from '../lib/theme.js';

  let theme = $state(getTheme());
  let current = $state('');
  let next = $state('');
  let error = $state('');
  let sessions = $state([]);
  const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  const apple = /iPhone|iPad/.test(navigator.userAgent) || (navigator.userAgent.includes('Mac') && navigator.maxTouchPoints > 1);
  async function install() {
    const prompt = app.install;
    app.install = null; // gilt nur einmal
    await prompt.prompt();
  }
  const guest = app.user.role === 'guest';
  const load = () => api.get('/me/sessions').then((result) => (sessions = result));
  if (!guest) {
    load();
    refreshBrowser();
  }

  async function changePassword(event) {
    event.preventDefault();
    error = '';
    try {
      await api.put('/me/password', { current, new: next });
      current = next = '';
      toast('Passwort geändert. Andere Geräte wurden abgemeldet.');
      await load();
    } catch (e) {
      error = e.message;
    }
  }
  async function end(session) {
    await api.delete(`/me/sessions/${session.id}`);
    await load();
  }
  async function logout() {
    const saved = Object.keys(offline.books).length;
    if (saved && !confirm(`Beim Abmelden ${saved === 1 ? 'wird ein offline gespeichertes Buch' : `werden ${saved} offline gespeicherte Bücher`} von diesem Gerät entfernt. Abmelden?`)) return;
    await clearDevice();
    await api.post('/logout');
    await loadUser();
    location.hash = '#/';
  }
  async function takeOver() {
    if (!confirm('In dein Konto übernehmen? Bei Büchern, die es doppelt gibt, gilt der neuere Stand.')) return;
    await api.post('/me/take-over');
    toast('Der Lesestand dieses Browsers ist jetzt in deinem Konto.');
    await loadUser();
  }
  function device(agent) {
    const find = (names) => names.find(([key]) => agent.includes(key))?.[1];
    const browser = find([['Edg', 'Edge'], ['OPR', 'Opera'], ['Firefox', 'Firefox'], ['FxiOS', 'Firefox'], ['Chrome', 'Chrome'], ['CriOS', 'Chrome'], ['Safari', 'Safari']]);
    const system = find([['Android', 'Android'], ['iPhone', 'iPhone'], ['iPad', 'iPad'], ['Windows', 'Windows'], ['Mac OS', 'Mac'], ['Linux', 'Linux']]);
    return [browser, system].filter(Boolean).join(' auf ') || 'Unbekanntes Gerät';
  }
  const date = (seconds) => new Date(seconds * 1000).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });
</script>

<div class="stack page">
  <div class="row spread">
    <h1>{guest ? 'Einstellungen' : app.user.username}</h1>
    {#if !guest}<button onclick={logout}>Abmelden</button>{/if}
  </div>

  <section class="panel">
    <label>Darstellung
      <select bind:value={theme} onchange={() => applyTheme(theme)}>
        <option value="auto">Wie das Gerät</option>
        <option value="light">Hell</option>
        <option value="dark">Dunkel</option>
      </select>
    </label>
  </section>

  {#if !installed}
    <section class="panel stack">
      <h2>Als App nutzen</h2>
      {#if !offline.supported}
        <p>Über eine sichere Adresse (<code>https://</code>) lässt sich Yomibako als App installieren, und du kannst Bücher zum Offline-Lesen speichern. Mit einem Reverse Proxy samt Zertifikat geht das auch im Heimnetz.</p>
      {:else if app.install}
        <p>Mit eigenem Symbol und ohne Browserleiste. Bücher speicherst du auf der Seite einer Serie zum Offline-Lesen.</p>
        <div><button onclick={install}>Installieren</button></div>
      {:else}
        <p>{apple ? 'Tippe in Safari auf Teilen und dann auf „Zum Home-Bildschirm“. Die App hat dort ihren eigenen Lesestand; mit einem Konto ist er überall gleich.' : 'Wähle im Menü des Browsers „App installieren“ oder „Zum Startbildschirm hinzufügen“.'} Bücher speicherst du auf der Seite einer Serie zum Offline-Lesen.</p>
      {/if}
    </section>
  {/if}

  {#if guest}
    <section class="panel stack">
      <h2>Lesestand</h2>
      <p>Fortschritt und Lesezeichen gehören zu diesem Browser. Andere sehen sie nicht. Löschst du seine Cookies, sind sie weg.</p>
      <p class="muted">Für denselben Lesestand auf mehreren Geräten kann dir der Admin ein Konto anlegen. <a href="#/login">Anmelden</a></p>
    </section>
  {:else}
  {#if app.user.browser.books || app.user.browser.bookmarks}
    <section class="panel stack">
      <h2>Lesestand dieses Browsers</h2>
      <p>Ohne Anmeldung wurde hier etwas gemerkt: <TakeOver browser={app.user.browser} />.</p>
      <div><button onclick={takeOver}>In mein Konto übernehmen</button></div>
    </section>
  {/if}
  <form class="panel stack" onsubmit={changePassword}>
    <h2>Passwort ändern</h2>
    <input class="hidden" autocomplete="username" value={app.user.username} readonly tabindex="-1" aria-hidden="true" />
    <label>Aktuelles Passwort<input type="password" autocomplete="current-password" bind:value={current} required /></label>
    <label>Neues Passwort (mindestens 8 Zeichen)<input type="password" autocomplete="new-password" minlength="8" bind:value={next} required /></label>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <button class="primary">Passwort ändern</button>
  </form>

  <section class="panel">
    <h2>Angemeldete Geräte</h2>
    <ul class="list">
      {#each sessions as session (session.id)}
        <li class="row spread">
          <div>
            <strong>{device(session.user_agent)}</strong>
            <p class="muted">{session.current ? 'Dieses Gerät' : `Zuletzt aktiv: ${date(session.last_seen)}`}</p>
          </div>
          {#if !session.current}<button onclick={() => end(session)}>Abmelden</button>{/if}
        </li>
      {/each}
    </ul>
  </section>
  {/if}
</div>

<style>
  .page { max-width: 560px; }
  .hidden { display: none; }
</style>

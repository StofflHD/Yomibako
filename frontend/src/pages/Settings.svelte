<script>
  import { api } from '../lib/api.js';
  import { app, toast } from '../lib/state.svelte.js';
  import { applyTheme, getTheme } from '../lib/theme.js';

  let theme = $state(getTheme());
  let current = $state('');
  let next = $state('');
  let error = $state('');
  let sessions = $state([]);
  const load = () => api.get('/me/sessions').then((result) => (sessions = result));
  load();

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
    await api.post('/logout');
    app.user = null;
    location.hash = '#/';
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
    <h1>{app.user.username}</h1>
    <button onclick={logout}>Abmelden</button>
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
</div>

<style>
  .page { max-width: 560px; }
  .hidden { display: none; }
</style>

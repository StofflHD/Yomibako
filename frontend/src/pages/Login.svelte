<script>
  import { api } from '../lib/api.js';
  import { app } from '../lib/state.svelte.js';

  let username = $state('');
  let password = $state('');
  let error = $state('');
  let busy = $state(false);

  async function submit(event) {
    event.preventDefault();
    busy = true;
    error = '';
    try {
      app.user = await api.post('/login', { username, password });
      if (app.route.page === 'login') location.replace(app.user.role === 'admin' ? '#/admin' : '#/');
    } catch (e) {
      error = e.message;
      password = '';
    }
    busy = false;
  }
</script>

<form class="panel stack" onsubmit={submit}>
  <h1>Anmelden</h1>
  {#if app.user.role === 'reader'}<p>Dafür brauchst du ein Admin-Konto.</p>
  {:else}<p class="muted">Zum Lesen nicht nötig. Angemeldet gilt der Lesestand deines Kontos; der dieses Browsers bleibt erhalten und ist nach dem Abmelden wieder da.</p>{/if}
  <label>Benutzername<input bind:value={username} autocomplete="username" autocapitalize="none" required /></label>
  <label>Passwort<input type="password" bind:value={password} autocomplete="current-password" required /></label>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  <button class="primary" disabled={busy}>Anmelden</button>
</form>

<style>
  form { width: min(100%, 400px); margin: 4vh auto 0; padding: 28px; }
</style>

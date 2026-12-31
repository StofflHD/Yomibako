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
    } catch (e) {
      error = e.message;
      password = '';
    }
    busy = false;
  }
</script>

<main>
  <form class="panel stack" onsubmit={submit}>
    <h1><img src="/icon.svg" alt="" width="36" height="36" />Yomibako</h1>
    <label>Benutzername<input bind:value={username} autocomplete="username" autocapitalize="none" required /></label>
    <label>Passwort<input type="password" bind:value={password} autocomplete="current-password" required /></label>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <button class="primary" disabled={busy}>Anmelden</button>
  </form>
</main>

<style>
  main { min-height: 100dvh; display: grid; place-items: center; padding: 20px; }
  form { width: min(100%, 360px); padding: 28px; }
  h1 { display: flex; gap: 12px; align-items: center; }
</style>

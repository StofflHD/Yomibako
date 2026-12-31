<script>
  import { t } from '../lib/i18n.svelte.js';
  import { api, loadUser, refreshBrowser } from '../lib/api.js';
  import { app, toast } from '../lib/state.svelte.js';
  import TakeOver from '../lib/TakeOver.svelte';

  let username = $state('');
  let password = $state('');
  let error = $state('');
  let busy = $state(false);
  let takeOver = $state(false);
  refreshBrowser();

  async function submit(event) {
    event.preventDefault();
    busy = true;
    error = '';
    try {
      await api.post('/login', { username, password });
      if (takeOver) {
        await api.post('/me/take-over').then(
          () => toast(t('Der Lesestand dieses Browsers ist jetzt in deinem Konto.')),
          () => toast(t('Der Lesestand ließ sich nicht übernehmen. Versuch es unter „Konto“ noch einmal.')),
        );
      }
      await loadUser();
      if (app.route.page === 'login') location.replace(app.user.role === 'admin' ? '#/admin' : '#/');
    } catch (e) {
      error = e.message;
      password = '';
    }
    busy = false;
  }
</script>

<form class="panel stack" onsubmit={submit}>
  <h1>{t('Anmelden')}</h1>
  {#if app.user.role === 'reader'}<p>{t('Dafür brauchst du ein Admin-Konto.')}</p>
  {:else if !app.user.login_required}<p class="muted">{t('Zum Lesen nicht nötig. Angemeldet gilt der Lesestand deines Kontos.')}</p>{/if}
  <label>{t('Benutzername')}<input bind:value={username} autocomplete="username" autocapitalize="none" required /></label>
  <label>{t('Passwort')}<input type="password" bind:value={password} autocomplete="current-password" required /></label>
  {#if app.user.role === 'guest' && (app.user.browser.books || app.user.browser.bookmarks)}
    <label class="check"><input type="checkbox" bind:checked={takeOver} />
      <span>{t('Lesestand dieses Browsers in mein Konto übernehmen (')}<TakeOver browser={app.user.browser} />)</span></label>
  {/if}
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  <button class="primary" disabled={busy}>{t('Anmelden')}</button>
</form>

<style>
  form { width: min(100%, 400px); margin: 4vh auto 0; padding: 28px; }
  .check { display: flex; align-items: flex-start; gap: 10px; }
  .check input { flex: none; width: 18px; height: 18px; min-height: 0; margin: 2px 0 0; }
</style>

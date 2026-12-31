<script>
  import { loadUser } from './lib/api.js';
  import { app, toast } from './lib/state.svelte.js';
  import Admin from './pages/Admin.svelte';
  import Bookmarks from './pages/Bookmarks.svelte';
  import Files from './pages/Files.svelte';
  import Home from './pages/Home.svelte';
  import Library from './pages/Library.svelte';
  import Login from './pages/Login.svelte';
  import Reader from './pages/Reader.svelte';
  import Series from './pages/Series.svelte';
  import Settings from './pages/Settings.svelte';

  let loading = $state(true);
  let offline = $state('');

  async function start() {
    loading = true;
    offline = '';
    try {
      await loadUser();
    } catch (error) {
      offline = error.message;
    }
    loading = false;
  }
  start();

  const pages = { '': Home, library: Library, series: Series, bookmarks: Bookmarks, settings: Settings };
  const adminPages = { files: Files, admin: Admin };
  const admin = $derived(app.user?.role === 'admin');
  const guest = $derived(app.user?.role === 'guest');
  const closed = $derived(guest && app.user.login_required);
  const Page = $derived.by(() => {
    if (closed) return Login;
    const { page } = app.route;
    if (adminPages[page]) return admin ? adminPages[page] : Login;
    if (page === 'login' && guest) return Login;
    return pages[page] ?? Home;
  });
  const links = $derived(closed ? [] : [
    ['', 'Start'],
    ['library', 'Bibliothek'],
    ['bookmarks', 'Lesezeichen'],
    ['settings', guest ? 'Einstellungen' : 'Konto'],
    ...(admin ? [['files', 'Dateien'], ['admin', 'Verwaltung']] : []),
    ...(guest ? [['login', 'Anmelden']] : []),
  ]);

  window.addEventListener('unhandledrejection', (event) => {
    if (event.reason instanceof Error) toast(event.reason.message);
  });
</script>

{#if offline}
  <main class="stack"><p>{offline}</p><button onclick={start}>Erneut versuchen</button></main>
{:else if loading}
  <!-- kurz leer, statt die falsche Navigation aufblitzen zu lassen -->
{:else if app.route.page === 'read' && !closed}
  {#key app.route.id}<Reader id={app.route.id} />{/key}
{:else}
  <header>
    <a class="brand" href="#/"><img src="/icon.svg" alt="" width="28" height="28" />Yomibako</a>
    <nav>
      {#each links as [page, label] (page)}
        <a href="#/{page}" aria-current={app.route.page === page ? 'page' : undefined}>{label}</a>
      {/each}
    </nav>
  </header>
  <main>{#key `${app.route.page}/${app.route.id}/${app.user.username}`}<Page />{/key}</main>
{/if}

<div class={['toast', { visible: app.toast }]} role="status">{app.toast}</div>

<style>
  header {
    display: flex; flex-wrap: wrap; align-items: center; gap: 4px 28px;
    padding: 10px max(20px, calc(50vw - 600px)); background: var(--panel); border-bottom: 1px solid var(--line);
  }
  .brand { display: flex; gap: 10px; align-items: center; font-weight: 800; text-decoration: none; }
  nav { display: flex; overflow-x: auto; margin: 0 -10px; }
  nav a { padding: 9px 10px; text-decoration: none; color: var(--muted); font-weight: 600; white-space: nowrap; }
  nav a:hover { color: var(--ink); }
  nav a:focus-visible { outline-offset: -3px; }
  nav a[aria-current] { color: var(--ink); box-shadow: inset 0 -3px var(--accent); }
  main { max-width: 1240px; margin: 0 auto; padding: 28px 20px 64px; }
  .toast {
    position: fixed; z-index: 50; left: 50%; bottom: calc(84px + env(safe-area-inset-bottom)); transform: translateX(-50%);
    width: max-content; max-width: calc(100vw - 32px); padding: 10px 16px; border-radius: 6px;
    background: var(--ink); color: var(--paper); visibility: hidden; pointer-events: none;
  }
  .toast.visible { visibility: visible; }
</style>

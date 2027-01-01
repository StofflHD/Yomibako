<script>
  import { t } from './lib/i18n.svelte.js';
  import { untrack } from 'svelte';
  import { loadUser, rememberedUser } from './lib/api.js';
  import { loadSaved, offline, sendPlaces } from './lib/offline.svelte.js';
  import { app, toast } from './lib/state.svelte.js';
  import Admin from './pages/Admin.svelte';
  import Bookmarks from './pages/Bookmarks.svelte';
  import ComicVine from './pages/ComicVine.svelte';
  import Files from './pages/Files.svelte';
  import Home from './pages/Home.svelte';
  import Library from './pages/Library.svelte';
  import Lists from './pages/Lists.svelte';
  import Login from './pages/Login.svelte';
  import Metadata from './pages/Metadata.svelte';
  import Offline from './pages/Offline.svelte';
  import Reader from './pages/Reader.svelte';
  import Series from './pages/Series.svelte';
  import Settings from './pages/Settings.svelte';
  import Trash from './pages/Trash.svelte';

  let loading = $state(true);
  let failed = $state('');

  async function start() {
    failed = '';
    try {
      await loadSaved().catch(() => {}); // etwa in privaten Fenstern gesperrt
      await loadUser();
      await sendPlaces(); // bevor eine Seite den alten Stand lädt
    } catch (error) {
      app.user ??= rememberedUser();
      failed = error.message;
    }
    loading = false;
  }
  start();

  // Zurück im Netz: wieder verbinden und nachtragen, was offline gelesen wurde.
  const reconnect = () => app.offline && document.visibilityState === 'visible' && start();
  window.addEventListener('online', reconnect);
  document.addEventListener('visibilitychange', reconnect);
  $effect(() => {
    if (app.user && !app.offline) untrack(sendPlaces);
  });

  const pages = { '': Home, library: Library, series: Series, bookmarks: Bookmarks, lists: Lists, offline: Offline, settings: Settings };
  const adminPages = { files: Files, trash: Trash, admin: Admin, metadata: Metadata, comicvine: ComicVine };
  const admin = $derived(app.user?.role === 'admin');
  const guest = $derived(app.user?.role === 'guest');
  const closed = $derived(guest && app.user.login_required && !app.offline);
  const savedCount = $derived(Object.keys(offline.books).length);
  // Beim Start ohne Verbindung bleibt nur, was auf dem Gerät liegt.
  const stranded = $derived(failed && app.offline && app.user && savedCount);
  const Page = $derived.by(() => {
    if (closed) return Login;
    const { page } = app.route;
    if (adminPages[page]) return admin ? adminPages[page] : Login;
    if (page === 'login' && guest) return Login;
    return pages[page] ?? Home;
  });
  const links = $derived(closed ? [] : [
    ['', t('Start')],
    ['library', t('Bibliothek')],
    ['lists', t('Listen')],
    ['bookmarks', t('Lesezeichen')],
    ...(savedCount || app.route.page === 'offline' ? [['offline', t('Offline')]] : []),
    ['settings', guest ? t('Einstellungen') : t('Konto')],
    ...(admin ? [['files', t('Dateien')], ['admin', t('Verwaltung')]] : []),
    ...(guest ? [['login', t('Anmelden')]] : []),
  ]);

  window.addEventListener('unhandledrejection', (event) => {
    if (event.reason instanceof Error) toast(event.reason.message);
  });
</script>

{#if failed && !stranded && !(app.user && !app.offline)}
  <main class="stack"><p>{failed}</p><button onclick={start}>{t('Erneut versuchen')}</button></main>
{:else if loading}
  <!-- kurz leer, statt die falsche Navigation aufblitzen zu lassen -->
{:else if app.route.page === 'read' && !closed}
  {#key app.route.id}<Reader id={app.route.id} />{/key}
{:else if stranded}
  <main><Offline retry={start} /></main>
{:else}
  <header>
    <a class="brand" href="#/"><img src="/icon.svg" alt="" width="28" height="28" />Yomibako</a>
    <nav>
      {#each links as [page, label] (page)}
        <a href="#/{page}" aria-current={app.route.page === page ? 'page' : undefined}>{label}</a>
      {/each}
    </nav>
  </header>
  <main>{#key `${app.route.page}/${app.route.id}/${app.user.username}`}<Page retry={start} />{/key}</main>
  {#if app.user.version}<footer class="muted">Yomibako {app.user.version}</footer>{/if}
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
  :global(#app) { min-height: 100dvh; }
  /* Auch auf kurzen Seiten ganz unten */
  footer { position: sticky; top: 100dvh; padding: 16px 20px calc(16px + env(safe-area-inset-bottom)); border-top: 1px solid var(--line); text-align: center; }
  .toast {
    position: fixed; z-index: 50; left: 50%; bottom: calc(84px + env(safe-area-inset-bottom)); transform: translateX(-50%);
    width: max-content; max-width: calc(100vw - 32px); padding: 10px 16px; border-radius: 6px;
    background: var(--ink); color: var(--paper); visibility: hidden; pointer-events: none;
  }
  .toast.visible { visibility: visible; }
</style>

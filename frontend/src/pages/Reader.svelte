<script>
  import { onDestroy, tick, untrack } from 'svelte';
  import { api, pageUrl } from '../lib/api.js';
  import { buildSpreads, spreadOf } from '../lib/spreads.js';
  import { app, toast } from '../lib/state.svelte.js';

  let { id } = $props();

  let book = $state(null);
  let error = $state('');
  let page = $state(0); // höchste gerade sichtbare Seite
  let menu = $state(false);
  let options = $state(false);
  let zoom = $state(1);
  let settings = $state({ mode: 'single', direction: 'rtl', fit: 'page' });
  let failedPages = $state({});
  let stage = $state();

  const spreads = $derived(book ? buildSpreads(book.dimensions, settings.mode) : []);
  const index = $derived(spreadOf(spreads, page));
  const rtl = $derived(settings.direction === 'rtl');
  const webtoon = $derived(settings.mode === 'webtoon');
  const bookmark = $derived(book?.bookmarks.find((m) => m.page === page));

  load();

  async function load() {
    try {
      const data = await api.get(`/books/${id}`);
      const asked = Number(app.route.query.get('page'));
      settings = data.settings ?? { mode: 'single', direction: data.default_direction, fit: 'page' };
      page = asked >= 1 ? Math.min(asked, data.page_count) - 1 : data.completed ? 0 : (data.page ?? 0);
      book = data;
      document.title = `${data.series_title} – ${data.title}`;
      await tick();
      restoreScroll();
    } catch (e) {
      error = e.message;
    }
  }

  // --- Fortschritt: gebündelt speichern, beim Verlassen sofort ---
  let saveTimer;
  let unsaved = null;
  $effect(() => {
    if (!book) return;
    unsaved = page;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 600);
  });
  function save() {
    clearTimeout(saveTimer);
    if (unsaved === null) return;
    const value = unsaved;
    unsaved = null;
    api.put(`/books/${id}/progress`, { page: value }, { keepalive: true }).catch((e) => {
      unsaved ??= value;
      toast(`Fortschritt nicht gespeichert. ${e.message}`);
    });
  }
  const onHide = () => document.visibilityState === 'hidden' && save();
  document.addEventListener('visibilitychange', onHide);
  window.addEventListener('pagehide', save);
  // Kommt bei „Zurück“ vor dem Seitenwechsel: erst speichern, dann lädt die Übersicht.
  window.addEventListener('popstate', save);
  onDestroy(() => {
    save();
    document.removeEventListener('visibilitychange', onHide);
    window.removeEventListener('pagehide', save);
    window.removeEventListener('popstate', save);
    document.title = 'Yomibako';
    if (document.fullscreenElement && app.route.page !== 'read') document.exitFullscreen();
  });

  // --- Nachbarseiten vorladen; Referenzen halten, damit nichts verworfen wird ---
  let preloaded = [];
  $effect(() => {
    if (!book || webtoon) return;
    preloaded = [index + 1, index + 2, index - 1]
      .flatMap((i) => spreads[i] ?? [])
      .map((p) => Object.assign(new Image(), { src: pageUrl(book, p) }));
  });

  // --- Blättern ---
  function show(i) {
    page = spreads[i].at(-1);
    stage?.scrollTo(0, 0);
  }
  function forward() {
    if (webtoon) return stage.scrollBy({ top: stage.clientHeight * 0.85, behavior: 'smooth' });
    if (index < spreads.length - 1) show(index + 1);
    else openNext();
  }
  function back() {
    if (webtoon) return stage.scrollBy({ top: -stage.clientHeight * 0.85, behavior: 'smooth' });
    if (index > 0) show(index - 1);
    else if (book.previous) toast('Das ist die erste Seite. Zum vorherigen Buch geht es über das Menü.');
  }
  function openNext() {
    page = book.page_count - 1; // auch wenn ein kurzer Webtoon nie gescrollt wurde
    unsaved = page;
    if (book.next) {
      toast(book.next.title);
      open(book.next.id);
    } else {
      toast('Das war das letzte Buch dieser Serie.');
      close();
    }
  }
  function open(bookId) {
    save();
    // Ersetzen statt anhängen: „Zurück“ führt aus dem Reader zur Übersicht.
    location.replace(`#/read/${bookId}`);
  }
  function close() {
    save();
    location.replace(`#/series/${book.series_id}`);
  }
  function jump(target) {
    if (webtoon) {
      page = target;
      restoreScroll();
    } else show(spreadOf(spreads, target));
  }

  // --- Webtoon: sichtbare Seite aus der Scrollposition ableiten ---
  function restoreScroll() {
    if (webtoon) stage?.querySelector(`[data-page="${page}"]`)?.scrollIntoView();
  }
  function onScroll() {
    if (!webtoon) return;
    const atEnd = stage.scrollTop + stage.clientHeight >= stage.scrollHeight - 4;
    if (atEnd) return void (page = book.page_count - 1);
    const middle = stage.getBoundingClientRect().top + stage.clientHeight / 2;
    let low = 0;
    const images = stage.querySelectorAll('[data-page]');
    for (let high = images.length - 1; low < high; ) {
      const mid = (low + high + 1) >> 1;
      if (images[mid].getBoundingClientRect().top <= middle) low = mid;
      else high = mid - 1;
    }
    page = low;
  }

  // --- Einstellungen ---
  async function change(values) {
    const keep = page;
    settings = { ...settings, ...values };
    zoom = 1;
    await tick();
    page = webtoon ? keep : spreads[spreadOf(spreads, keep)].at(-1);
    restoreScroll();
    await api.put(`/series/${book.series_id}/settings`, settings);
  }
  async function setZoom(value) {
    zoom = Math.min(4, Math.max(webtoon ? 0.4 : 1, Math.round(value * 100) / 100));
    await tick();
    restoreScroll();
  }
  async function toggleBookmark() {
    if (bookmark) {
      const old = bookmark;
      await api.delete(`/bookmarks/${old.id}`);
      book.bookmarks = book.bookmarks.filter((m) => m.id !== old.id);
      toast('Lesezeichen entfernt');
    } else {
      const mark = await api.post('/bookmarks', { book_id: id, page });
      book.bookmarks.push(mark);
      toast(`Seite ${mark.page + 1} gemerkt`);
    }
  }
  function fullscreen() {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen?.();
  }

  // --- Eingaben ---
  function onKey(event) {
    if (!book || event.ctrlKey || event.metaKey || event.altKey) return;
    const control = event.target.closest?.('input, select, button, a');
    if (event.key === 'Escape') return options ? (options = false) : menu ? (menu = false) : close();
    // Bedienelemente behalten ihre eigenen Tasten.
    if (control && (control.matches('input, select') || [' ', 'Enter'].includes(event.key))) return;
    const actions = {
      ArrowLeft: rtl && !webtoon ? forward : back,
      ArrowRight: rtl && !webtoon ? back : forward,
      ' ': event.shiftKey ? back : forward,
      PageDown: forward,
      PageUp: back,
      Home: () => jump(0),
      End: () => jump(book.page_count - 1),
      b: toggleBookmark,
      f: fullscreen,
      m: () => (menu = !menu),
      '+': () => setZoom(zoom + 0.25),
      '-': () => setZoom(zoom - 0.25),
      0: () => setZoom(1),
    };
    const action = actions[event.key.length === 1 ? event.key.toLowerCase() : event.key];
    if (action) {
      event.preventDefault();
      action();
    }
  }

  function onClick(event) {
    if (swiped || event.target.closest('button, a')) return;
    const x = event.clientX / window.innerWidth;
    if (menu || webtoon || (x > 0.33 && x < 0.67)) {
      menu = !menu;
      options = false;
    } else if (x < 0.5 === rtl) forward();
    else back();
  }

  let touch = null;
  let swiped = false;
  function onTouchStart(event) {
    swiped = false;
    // Bei vergrößerter Ansicht verschiebt Wischen das Bild.
    const zoomed = zoom > 1 || (window.visualViewport?.scale ?? 1) > 1.05;
    touch = event.touches.length === 1 && !zoomed && !webtoon ? event.touches[0] : null;
  }
  function onTouchEnd(event) {
    if (!touch) return;
    const dx = event.changedTouches[0].clientX - touch.clientX;
    const dy = event.changedTouches[0].clientY - touch.clientY;
    touch = null;
    if (Math.abs(dx) < 50 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    swiped = true;
    setTimeout(() => (swiped = false), 400);
    if (dx > 0 === rtl) forward();
    else back();
  }

  $effect(() => {
    app.route; // Lesezeichen im bereits geöffneten Buch anspringen
    untrack(() => {
      const asked = Number(app.route.query.get('page'));
      if (book && asked >= 1) jump(Math.min(asked, book.page_count) - 1);
    });
  });
</script>

<svelte:window onkeydown={onKey} />

{#snippet image(p, style)}
  {#if failedPages[p]}
    <div class="failed" data-page={p}>Seite {p + 1} lässt sich nicht anzeigen.</div>
  {:else}
    <img
      src={pageUrl(book, p)} alt="Seite {p + 1}" data-page={p} {style} draggable="false"
      loading={webtoon ? 'lazy' : 'eager'} onerror={() => (failedPages[p] = true)}
    />
  {/if}
{/snippet}

{#if error}
  <main class="message"><p>{error}</p><a class="button" href="#/library">Zur Bibliothek</a></main>
{:else if book}
  <!-- Tastatur und Menü bieten dieselben Aktionen wie Tippen und Wischen. -->
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div
    class={['stage', { webtoon, width: settings.fit === 'width' }]} style:--zoom={zoom}
    bind:this={stage} onclick={onClick} onscroll={onScroll} ontouchstart={onTouchStart} ontouchend={onTouchEnd}
  >
    {#if webtoon}
      <div class="strip">
        {#each book.dimensions as [width, height], p (p)}
          {@render image(p, width ? `aspect-ratio: ${width} / ${height}` : 'min-height: 50vh')}
        {/each}
        <div class="end">
          <button class="primary" onclick={openNext}>{book.next ? `Weiter: ${book.next.title}` : 'Zurück zur Serie'}</button>
        </div>
      </div>
    {:else}
      <div class={['view', { pair: spreads[index].length === 2 }]} dir={settings.direction}>
        {#each spreads[index] as p (p)}{@render image(p)}{/each}
      </div>
    {/if}
  </div>

  {#if !menu}
    <button class="open-menu" onclick={() => (menu = true)}>Menü</button>
  {:else}
    <div class="bar top">
      <button onclick={close}>Zurück</button>
      <div class="title"><strong>{book.series_title}</strong><span>{book.title}</span></div>
      <button onclick={toggleBookmark} aria-pressed={!!bookmark}>{bookmark ? 'Gemerkt' : 'Merken'}</button>
    </div>
    <div class="bar bottom">
      {#if options}
        <div class="options">
          <label>Ansicht
            <select value={settings.mode} onchange={(e) => change({ mode: e.currentTarget.value })}>
              <option value="single">Einzelseite</option>
              <option value="double">Doppelseite</option>
              <option value="webtoon">Webtoon (scrollen)</option>
            </select>
          </label>
          <label>Leserichtung
            <select value={settings.direction} disabled={webtoon} onchange={(e) => change({ direction: e.currentTarget.value })}>
              <option value="rtl">Rechts nach links</option>
              <option value="ltr">Links nach rechts</option>
            </select>
          </label>
          <label>Größe
            <select value={settings.fit} disabled={webtoon} onchange={(e) => change({ fit: e.currentTarget.value })}>
              <option value="page">Ganze Seite</option>
              <option value="width">Volle Breite</option>
            </select>
          </label>
          <div class="zoom">
            <button onclick={() => setZoom(zoom - 0.25)} aria-label="Verkleinern">−</button>
            <span>{Math.round(zoom * 100)} %</span>
            <button onclick={() => setZoom(zoom + 0.25)} aria-label="Vergrößern">+</button>
          </div>
        </div>
      {/if}
      <div class="slider">
        <span>{page + 1} / {book.page_count}</span>
        <input
          type="range" min="0" max={book.page_count - 1} value={page} dir={webtoon ? 'ltr' : settings.direction}
          aria-label="Seite" aria-valuetext="Seite {page + 1} von {book.page_count}"
          oninput={(e) => jump(Number(e.currentTarget.value))}
        />
      </div>
      <div class="actions">
        <button disabled={!book.previous} onclick={() => open(book.previous.id)}>Voriges</button>
        <button onclick={() => (options = !options)} aria-expanded={options}>Ansicht</button>
        {#if document.fullscreenEnabled}<button onclick={fullscreen}>Vollbild</button>{/if}
        <button disabled={!book.next} onclick={() => open(book.next.id)}>Nächstes</button>
      </div>
    </div>
  {/if}
{/if}

<style>
  /* Der Reader ist immer dunkel, unabhängig vom gewählten Design. */
  .stage {
    position: fixed; inset: 0; overflow: auto; background: #0b0c0d; color: #eceeee;
    touch-action: manipulation; user-select: none; -webkit-user-select: none;
  }
  .view { display: flex; min-width: 100%; min-height: 100%; width: fit-content; }
  .view img { margin: auto; object-fit: contain; width: calc(100vw * var(--zoom)); height: calc(100dvh * var(--zoom)); }
  .view.pair img { width: calc(50vw * var(--zoom)); margin: auto 0; }
  /* Beide Seiten zur Mitte hin ausrichten, damit kein Spalt entsteht. */
  .view.pair[dir='rtl'] img:first-child, .view.pair[dir='ltr'] img:last-child { object-position: left; }
  .view.pair[dir='rtl'] img:last-child, .view.pair[dir='ltr'] img:first-child { object-position: right; }
  .width .view img { height: auto; }
  .strip { width: calc(min(100vw, 800px) * var(--zoom)); margin: 0 auto; }
  .strip img { width: 100%; height: auto; }
  .end { padding: 48px 16px 120px; text-align: center; }
  .failed { display: grid; place-items: center; min-height: 50vh; margin: auto; padding: 20px; color: #a0a8ac; }

  .open-menu {
    position: fixed; top: calc(8px + env(safe-area-inset-top)); left: 8px; opacity: 0;
    background: #1c1f22; color: #eceeee; border-color: #4a5156; pointer-events: none;
  }
  .open-menu:focus-visible { opacity: 1; }

  .bar { position: fixed; left: 0; right: 0; background: #1c1f22; color: #eceeee; padding: 10px 14px; }
  .bar button, .bar select { background: #2a2e32; color: #eceeee; border-color: #4a5156; }
  .bar label { color: #a0a8ac; }
  .top { top: 0; padding-top: calc(10px + env(safe-area-inset-top)); display: flex; gap: 14px; align-items: center; }
  .title { flex: 1; min-width: 0; display: grid; line-height: 1.3; }
  .title > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .title span { color: #a0a8ac; font-size: 0.9rem; }
  .bar button[aria-pressed='true'] { background: #ff7a63; border-color: #ff7a63; color: #1d0905; }
  .bottom { bottom: 0; padding-bottom: calc(10px + env(safe-area-inset-bottom)); display: grid; gap: 10px; }
  .bottom > div { width: min(100%, 760px); margin: 0 auto; }
  .slider { display: flex; gap: 14px; align-items: center; font-variant-numeric: tabular-nums; }
  .slider input { flex: 1; padding: 0; border: 0; background: none; accent-color: #ff7a63; }
  .actions { display: flex; gap: 8px; }
  .actions button { flex: 1; padding: 0 6px; }
  .options { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; align-items: end; }
  .options select { width: 100%; }
  .zoom { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-variant-numeric: tabular-nums; }
  .message { display: grid; place-items: center; align-content: center; gap: 16px; min-height: 100dvh; padding: 20px; text-align: center; }
</style>

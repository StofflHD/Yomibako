<script>
  import { t } from '../lib/i18n.svelte.js';
  import { onDestroy, tick, untrack } from 'svelte';
  import { api, pageUrl } from '../lib/api.js';
  import { offline } from '../lib/offline.svelte.js';
  import { getPlace, notePlace, placeSent } from '../lib/places.js';
  import { loadDisplay, saveDisplay } from '../lib/display.js';
  import { matchPair, measure } from '../lib/crop.js';
  import { buildSpreads, sectionStart, spreadOf } from '../lib/spreads.js';
  import { app, owner, toast } from '../lib/state.svelte.js';

  let { id } = $props();

  let book = $state(null);
  let error = $state('');
  let page = $state(0); // höchste gerade sichtbare Seite
  let menu = $state(false);
  let options = $state(false);
  let zoom = $state(1);
  let display = $state(loadDisplay());
  $effect(() => saveDisplay(display));
  let settings = $state({ mode: 'single', direction: 'auto', fit: 'page', crop: false });
  let overview = $state(false);
  let borders = $state({}); // gemessene Ränder je Seite; null = keine
  let failedPages = $state({});
  let stage = $state();

  const spreads = $derived(book ? buildSpreads(book.dimensions, settings.mode, book.solo) : []);
  const index = $derived(spreadOf(spreads, page));
  const direction = $derived(settings.direction === 'auto' ? book?.default_direction : settings.direction);
  const rtl = $derived(direction === 'rtl');
  const webtoon = $derived(settings.mode === 'webtoon');
  const bookmark = $derived(book?.bookmarks.find((m) => m.page === page));

  // Aus einer Leseliste geöffnet: deren Reihenfolge gilt, und zurück geht es auch dorthin.
  const list = Number(app.route.query.get('list')) || 0;

  load();

  async function load() {
    try {
      const data = await api.get(`/books/${id}${list ? `?list=${list}` : ''}`);
      const asked = Number(app.route.query.get('page'));
      // Ohne Verbindung kennt nur dieses Gerät den letzten Stand.
      const place = data.offline ? getPlace(id, owner()) : undefined;
      if (place !== undefined) Object.assign(data, { page: place, completed: false });
      settings = data.settings ?? { mode: 'single', direction: 'auto', fit: 'page', crop: false };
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
    const at = notePlace(id, value, owner());
    api.put(`/books/${id}/progress`, { page: value }, { keepalive: true }).then(() => placeSent(id, at, !!offline.books[id]), (e) => {
      if (offline.books[id] && app.offline) return; // wird nachgetragen
      unsaved ??= value;
      toast(t('Fortschritt nicht gespeichert. {0}', e.message));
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
      .map((p) => Object.assign(new Image(), { src: pageUrl(book, p, display.small) }));
  });

  // --- Ränder: sichtbare Seiten und Nachbarn messen, damit beim Blättern nichts springt ---
  const cropping = $derived(settings.crop && !webtoon);
  const measuring = new Set();
  $effect(() => {
    if (!book || !cropping) return;
    for (const p of [index, index + 1, index + 2, index - 1].flatMap((i) => spreads[i] ?? [])) {
      if (measuring.has(p)) continue;
      measuring.add(p);
      measure(pageUrl(book, p, display.small)).then((box) => (borders[p] = box), () => (borders[p] = null));
    }
  });
  const crops = $derived.by(() => {
    const spread = spreads[index] ?? [];
    const boxes = spread.map((p) => borders[p]);
    if (boxes.includes(undefined)) return undefined; // wird noch gemessen
    return spread.length === 2 ? matchPair(...boxes, rtl) : boxes;
  });

  // --- Doppelseiten versetzen ---
  async function shift() {
    if (settings.mode !== 'double') return toast(t('Versetzen geht nur in der Doppelseiten-Ansicht.'));
    const start = sectionStart(book.dimensions, page);
    if (start === null) return toast(t('Hier gibt es keine Doppelseiten zum Versetzen.'));
    const keep = spreads[index][0];
    book.solo = book.solo.includes(start) ? book.solo.filter((p) => p !== start) : [...book.solo, start];
    page = spreads[spreadOf(spreads, keep)].at(-1);
    await api.put(`/books/${id}/solo`, { pages: book.solo });
  }

  // --- Seitenübersicht ---
  const marked = $derived(new Set(book?.bookmarks.map((m) => m.page)));
  function openOverview() {
    menu = options = false;
    overview = true;
  }
  function pick(target) {
    overview = false;
    jump(target);
  }
  const showCurrent = (node) => {
    node.scrollIntoView({ block: 'center' });
    node.focus({ preventScroll: true });
  };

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
    else if (book.previous) toast(t('Das ist die erste Seite. Zum vorherigen Buch geht es über das Menü.'));
  }
  function openNext() {
    page = book.page_count - 1; // auch wenn ein kurzer Webtoon nie gescrollt wurde
    unsaved = page;
    if (book.next) {
      toast(book.next.title);
      open(book.next.id);
    } else {
      toast(book.list_id ? t('Das war das letzte Buch dieser Liste.') : t('Das war das letzte Buch dieser Serie.'));
      close();
    }
  }
  function open(bookId) {
    save();
    // Ersetzen statt anhängen: „Zurück“ führt aus dem Reader zur Übersicht.
    location.replace(`#/read/${bookId}${book.list_id ? `?list=${book.list_id}` : ''}`);
  }
  function close() {
    save();
    location.replace(app.offline ? '#/offline' : book.list_id ? `#/lists/${book.list_id}` : `#/series/${book.series_id}`);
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
      toast(t('Lesezeichen entfernt'));
    } else {
      const mark = await api.post('/bookmarks', { book_id: id, page });
      book.bookmarks.push(mark);
      toast(t('Seite {0} gemerkt', mark.page + 1));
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
    if (overview) return event.key === 'Escape' || event.key.toLowerCase() === 'o' ? void (overview = false) : undefined;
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
      o: openOverview,
      r: () => webtoon ? toast(t('Im Webtoon-Modus bleiben die Ränder stehen.')) : change({ crop: !settings.crop }),
      v: shift,
      s: () => (display.sepia = !display.sepia),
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
    <div class="failed" data-page={p}>{t('Seite {0} lässt sich nicht anzeigen.', p + 1)}</div>
  {:else}
    <img
      src={pageUrl(book, p, display.small)} alt={t('Seite {0}', p + 1)} data-page={p} {style} draggable="false"
      loading={webtoon ? 'lazy' : 'eager'} onerror={() => (failedPages[p] = true)}
    />
  {/if}
{/snippet}

{#snippet thumb(p)}
  <img src="/api/books/{book.id}/thumbs/{p}?v={book.version}" alt={t('Zu Seite {0}', p + 1)} loading="lazy" />
  <span aria-hidden="true">{p + 1}</span>
  {#if marked.has(p)}<span class="mark">{t('Gemerkt')}</span>{/if}
{/snippet}

{#snippet cropped(p, box, align)}
  <!-- SVG statt CSS: zeigt überall nur den Ausschnitt und verhält sich sonst wie ein Bild. -->
  <svg
    role="img" aria-label={t('Seite {0}', p + 1)} data-page={p} preserveAspectRatio="{align}YMid"
    viewBox="{box.left * box.width} {box.top * box.height} {(1 - box.left - box.right) * box.width} {(1 - box.top - box.bottom) * box.height}"
  >
    <image href={pageUrl(book, p, display.small)} width={box.width} height={box.height} />
  </svg>
{/snippet}

{#if error}
  <main class="message"><p>{error}</p><a class="button" href={app.offline ? '#/offline' : '#/library'}>{app.offline ? t('Gespeicherte Bücher') : t('Zur Bibliothek')}</a></main>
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
          <button class="primary" onclick={openNext}>{book.next ? t('Weiter: {0}', book.next.title) : book.list_id ? t('Zurück zur Liste') : t('Zurück zur Serie')}</button>
        </div>
      </div>
    {:else}
      <div class={['view', { pair: spreads[index].length === 2 }]} dir={direction}>
        {#if !cropping || crops}
          {#each spreads[index] as p, i (p)}
            {@const box = cropping && crops[i]}
            {#if box}{@render cropped(p, box, spreads[index].length === 1 ? 'xMid' : (i === 0) === rtl ? 'xMin' : 'xMax')}
            {:else}{@render image(p)}{/if}
          {/each}
        {/if}
      </div>
    {/if}
  </div>

  <!-- Farbflächen statt CSS-Filter: Die wären bei langen Webtoons zu langsam. -->
  {#if display.sepia}<div class="sepia"></div>{/if}
  {#if display.brightness < 100}<div class="dim" style:opacity={1 - display.brightness / 100}></div>{/if}

  {#if overview}
    <div class="overview" role="dialog" aria-modal="true" aria-label={t('Seitenübersicht')}>
      <div class="bar top">
        <div class="title"><strong>{t('Seiten')}</strong><span>{book.title}</span></div>
        <button onclick={() => (overview = false)}>{t('Schließen')}</button>
      </div>
      <ol dir={webtoon ? 'ltr' : direction}>
        {#each book.dimensions as [width, height], p (p)}
          <li class={{ wide: width > height }}>
            {#if spreads[index].includes(p)}
              <button {@attach p === spreads[index][0] && showCurrent} aria-current="page" onclick={() => pick(p)}>{@render thumb(p)}</button>
            {:else}
              <button onclick={() => pick(p)}>{@render thumb(p)}</button>
            {/if}
          </li>
        {/each}
      </ol>
    </div>
  {:else if !menu}
    <button class="open-menu" onclick={() => (menu = true)}>{t('Menü')}</button>
  {:else}
    <div class="bar top">
      <button onclick={close}>{t('Zurück')}</button>
      <div class="title"><strong>{book.series_title}</strong><span>{book.title}</span></div>
      <button onclick={toggleBookmark} aria-pressed={!!bookmark}>{bookmark ? t('Gemerkt') : t('Merken')}</button>
    </div>
    <div class="bar bottom">
      {#if options}
        <div class="options">
          <label>{t('Ansicht')}
            <select value={settings.mode} onchange={(e) => change({ mode: e.currentTarget.value })}>
              <option value="single">{t('Einzelseite')}</option>
              <option value="double">{t('Doppelseite')}</option>
              <option value="webtoon">{t('Webtoon (scrollen)')}</option>
            </select>
          </label>
          <label>{t('Leserichtung')}
            <select value={settings.direction} disabled={webtoon} onchange={(e) => change({ direction: e.currentTarget.value })}>
              <option value="auto">{t('Automatisch')}</option>
              <option value="rtl">{t('Rechts nach links')}</option>
              <option value="ltr">{t('Links nach rechts')}</option>
            </select>
          </label>
          <label>{t('Größe')}
            <select value={settings.fit} disabled={webtoon} onchange={(e) => change({ fit: e.currentTarget.value })}>
              <option value="page">{t('Ganze Seite')}</option>
              <option value="width">{t('Volle Breite')}</option>
            </select>
          </label>
          <label>{t('Ränder')}
            <select value={settings.crop ? 'crop' : 'keep'} disabled={webtoon} onchange={(e) => change({ crop: e.currentTarget.value === 'crop' })}>
              <option value="keep">{t('Behalten')}</option>
              <option value="crop">{t('Abschneiden')}</option>
            </select>
          </label>
          <label>{t('Bilder')}
            <select value={display.small ? 'small' : 'original'} onchange={(e) => (display.small = e.currentTarget.value === 'small')}>
              <option value="original">{t('Original')}</option>
              <option value="small">{t('Kleiner, spart Daten')}</option>
            </select>
          </label>
          <label>{t('Farbton')}
            <select value={display.sepia ? 'sepia' : 'normal'} onchange={(e) => (display.sepia = e.currentTarget.value === 'sepia')}>
              <option value="normal">{t('Normal')}</option>
              <option value="sepia">{t('Sepia')}</option>
            </select>
          </label>
          <label>{t('Helligkeit, {0} %', display.brightness)}
            <input type="range" min="30" max="100" step="5" bind:value={display.brightness} aria-label={t('Helligkeit')} />
          </label>
          {#if settings.mode === 'double'}<button onclick={shift}>{t('Um eine Seite versetzen')}</button>{/if}
          <div class="zoom">
            <button onclick={() => setZoom(zoom - 0.25)} aria-label={t('Verkleinern')}>−</button>
            <span>{Math.round(zoom * 100)} %</span>
            <button onclick={() => setZoom(zoom + 0.25)} aria-label={t('Vergrößern')}>+</button>
          </div>
        </div>
      {/if}
      <div class="slider">
        <span>{page + 1} / {book.page_count}</span>
        <input
          type="range" min="0" max={book.page_count - 1} value={page} dir={webtoon ? 'ltr' : direction}
          aria-label={t('Seite')} aria-valuetext={t('Seite {0} von {1}', page + 1, book.page_count)}
          oninput={(e) => jump(Number(e.currentTarget.value))}
        />
      </div>
      <div class="actions">
        <button disabled={!book.previous} onclick={() => open(book.previous.id)}>{t('Voriges')}</button>
        <button onclick={() => (options = !options)} aria-expanded={options}>{t('Ansicht')}</button>
        <button onclick={openOverview}>{t('Seiten')}</button>
        {#if document.fullscreenEnabled}<button onclick={fullscreen}>{t('Vollbild')}</button>{/if}
        <button disabled={!book.next} onclick={() => open(book.next.id)}>{t('Nächstes')}</button>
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
  .view :is(img, svg) { display: block; flex: none; margin: auto; object-fit: contain; width: calc(100vw * var(--zoom)); height: calc(100dvh * var(--zoom)); }
  .view.pair :is(img, svg) { width: calc(50vw * var(--zoom)); margin: auto 0; }
  /* Beide Seiten zur Mitte hin ausrichten, damit kein Spalt entsteht. */
  .view.pair[dir='rtl'] img:first-child, .view.pair[dir='ltr'] img:last-child { object-position: left; }
  .view.pair[dir='rtl'] img:last-child, .view.pair[dir='ltr'] img:first-child { object-position: right; }
  .width .view :is(img, svg) { height: auto; }
  .strip { width: calc(min(100vw, 800px) * var(--zoom)); margin: 0 auto; }
  .strip img { width: 100%; height: auto; }
  .end { padding: 48px 16px 120px; text-align: center; }
  .failed { display: grid; place-items: center; min-height: 50vh; margin: auto; padding: 20px; color: #a0a8ac; }

  .sepia, .dim { position: fixed; inset: 0; pointer-events: none; }
  .sepia { background: #f3dcb2; mix-blend-mode: multiply; }
  .dim { z-index: 20; background: #000; } /* auch über Leisten und Übersicht */

  .open-menu {
    position: fixed; top: calc(8px + env(safe-area-inset-top)); left: 8px; opacity: 0;
    background: #1c1f22; color: #eceeee; border-color: #4a5156; pointer-events: none;
  }
  .open-menu:focus-visible { opacity: 1; }

  .overview { position: fixed; inset: 0; overflow: auto; background: #0b0c0d; color: #eceeee; }
  .overview .bar { position: sticky; z-index: 1; }
  ol { list-style: none; margin: 0; padding: 14px 14px calc(14px + env(safe-area-inset-bottom)); display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 12px; }
  li.wide { grid-column: span 2; }
  li button { position: relative; display: grid; gap: 4px; width: 100%; height: 100%; padding: 4px; background: none; color: #a0a8ac; border: 2px solid transparent; font-variant-numeric: tabular-nums; }
  li button:hover { border-color: #4a5156; }
  li button[aria-current] { border-color: #ff7a63; color: #eceeee; }
  li img { width: 100%; aspect-ratio: 2 / 3; object-fit: contain; background: #1c1f22; font-size: 0.8rem; }
  li.wide img { aspect-ratio: 4 / 3; }
  .mark { position: absolute; top: 8px; right: 8px; padding: 1px 6px; border-radius: 4px; background: #ff7a63; color: #1d0905; font-size: 0.75rem; }

  .bar { position: fixed; left: 0; right: 0; background: #1c1f22; color: #eceeee; padding: 10px 14px; }
  .bar button, .bar select { background: #2a2e32; color: #eceeee; border-color: #4a5156; }
  .bar label { color: #a0a8ac; }
  .top { top: 0; padding-top: calc(10px + env(safe-area-inset-top)); display: flex; gap: 14px; align-items: center; }
  .title { flex: 1; min-width: 0; display: grid; line-height: 1.3; }
  .title > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .title span { color: #a0a8ac; font-size: 0.9rem; }
  .bar button[aria-pressed='true'] { background: #ff7a63; border-color: #ff7a63; color: #1d0905; }
  .bottom { bottom: 0; padding-bottom: calc(10px + env(safe-area-inset-bottom)); display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .bottom > div { width: min(100%, 760px); margin: 0 auto; }
  .slider { display: flex; gap: 14px; align-items: center; font-variant-numeric: tabular-nums; }
  .slider input { flex: 1; padding: 0; border: 0; background: none; accent-color: #ff7a63; }
  .actions { display: flex; gap: 8px; }
  .actions button { flex: 1 1 auto; min-width: 0; padding: 0 6px; }
  @media (max-width: 480px) { .actions { gap: 5px; } .actions button { font-size: 0.82rem; padding: 0 3px; } }
  .options { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; align-items: end; }
  .options select { width: 100%; }
  .options input { width: 100%; padding: 0; border: 0; background: none; accent-color: #ff7a63; }
  .zoom { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-variant-numeric: tabular-nums; }
  .message { display: grid; place-items: center; align-content: center; gap: 16px; min-height: 100dvh; padding: 20px; text-align: center; }
</style>

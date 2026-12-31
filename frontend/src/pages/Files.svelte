<script>
  import { locale, t, tr } from '../lib/i18n.svelte.js';
  import { tick } from 'svelte';
  import { api } from '../lib/api.js';
  import { ARCHIVE, plan, readDrop } from '../lib/folder.js';
  import { app, toast } from '../lib/state.svelte.js';
  import { addUploads, uploads } from '../lib/uploads.svelte.js';

  // .r00, .r01 … sind Teile alter mehrteiliger RAR-Archive.
  const ACCEPT = ['.cbz', '.cbr', '.cb7', '.zip', '.rar', '.7z', '.pdf', ...Array.from({ length: 100 }, (_, n) => `.r${String(n).padStart(2, '0')}`)].join();
  const path = $derived(app.route.query.get('path') ?? '');
  const crumbs = $derived(path ? path.split('/').map((name, i, all) => ({ name, path: all.slice(0, i + 1).join('/') })) : []);

  let data = $state(null);
  let missing = $state('');
  let selected = $state([]);
  let dragOver = $state(null); // Pfad des Ordners unter dem Mauszeiger
  let dragged = null; // Pfade, die gerade gezogen werden
  let dialog = $state();
  let action = $state(null); // { type, paths, name, folder, folders }
  let error = $state('');
  let busy = $state(false);
  let picker = $state();
  let folderPicker = $state();

  const link = (target) => `#/files${target ? `?path=${encodeURIComponent(target)}` : ''}`;
  const entries = $derived(data?.entries ?? []);
  const allSelected = $derived(entries.length > 0 && selected.length === entries.length);

  let latest = 0;
  async function load(target) {
    const run = ++latest;
    try {
      const result = await api.get(`/admin/files?path=${encodeURIComponent(target)}`);
      if (run !== latest) return;
      data = result;
      missing = '';
      // Auswahl nur behalten, soweit es die Einträge noch gibt.
      selected = selected.filter((p) => result.entries.some((e) => e.path === p));
    } catch (e) {
      if (run === latest) [data, missing] = [null, e.message];
    }
  }
  $effect(() => {
    uploads.finished; // nach jedem fertigen Upload neu laden
    load(path);
  });

  // --- Hochladen ---
  const count = (n, one, many) => (n === 1 ? t('Eine {0}', one) : `${n} ${many}`);
  async function upload(found, folder = path) {
    if (!found.length) return;
    let { items, skipped } = plan(found, folder);
    if (!items.length) return toast(t('Hier ist nichts zum Hochladen dabei. Es gehen CBZ, CBR, CB7, ZIP, RAR, 7Z, PDF und Ordner mit Bildern.'));

    // Vorab prüfen: Das erspart das Übertragen großer Dateien, die es schon gibt.
    const target = (f) => (f.folder ? `${f.folder}/${f.name}` : f.name);
    const existing = await api.post('/admin/uploads/check', { paths: items.flatMap((i) => i.files.map(target)) });
    const present = (f) => existing[target(f)] === f.file.size;
    const before = items.length;
    items = items.map((i) => ({ ...i, files: i.files.filter((f) => !present(f)) })).filter((i) => i.files.length);
    const same = before - items.length;

    const total = items.reduce((sum, i) => sum + i.files.reduce((s, f) => s + f.file.size, 0), 0);
    const free = data?.free ?? Infinity;
    if (total > free) return toast(t('Dafür ist nicht genug Platz: {0} nötig, {1} frei.', size(total), size(free)));
    const notes = [
      same && (same === 1 ? t('Ein Buch gibt es hier schon.') : t('{0} Bücher gibt es hier schon.', same)),
      skipped && t('{0} übersprungen.', count(skipped, t('andere Datei'), t('andere Dateien'))),
    ].filter(Boolean);
    if (notes.length) toast(notes.join(' '));
    addUploads(items);
  }
  const picked = (event) => {
    const input = event.currentTarget;
    upload([...input.files].map((file) => ({ file, path: file.webkitRelativePath || file.name })));
    input.value = '';
  };
  const canPickFolders = 'webkitdirectory' in document.createElement('input');
  const finished = $derived(uploads.queue.filter((u) => u.status === 'done').length);

  // --- Verschieben mit der Maus ---
  const isFiles = (event) => event.dataTransfer.types.includes('Files');
  function dragStart(event, entry) {
    dragged = selected.includes(entry.path) ? [...selected] : [entry.path];
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', dragged.join('\n'));
  }
  function over(event, target) {
    if (!dragged && !isFiles(event)) return;
    if (dragged?.includes(target)) return;
    event.preventDefault();
    event.stopPropagation();
    dragOver = target;
  }
  async function drop(event, target) {
    event.preventDefault();
    event.stopPropagation();
    dragOver = null;
    const paths = dragged;
    dragged = null;
    if (!paths) return upload(await readDrop(event.dataTransfer), target);
    if (target !== path) await move(paths, target);
  }
  async function move(paths, folder) {
    await api.post('/admin/files/move', { paths, folder });
    toast(t('{0} nach {1} verschoben', paths.length === 1 ? paths[0].split('/').at(-1) : t('{0} Einträge', paths.length), folder || t('Lokale Dateien')));
    selected = [];
    await load(path);
  }

  // --- Dialoge ---
  async function ask(type, paths = []) {
    action = { type, paths, name: type === 'rename' ? paths[0].split('/').at(-1) : '', folder: path, folders: [] };
    error = '';
    if (type === 'move') {
      const all = await api.get('/admin/files/folders');
      action.folders = ['', ...all].filter((f) => !paths.some((p) => f === p || f.startsWith(`${p}/`)));
    }
    await tick();
    dialog.showModal();
    const input = dialog.querySelector('input');
    if (type === 'rename' && input) {
      const dot = action.name.match(ARCHIVE)?.index ?? action.name.length;
      input.setSelectionRange(0, dot);
    }
  }
  async function submit(event) {
    event.preventDefault();
    const { type, paths, name, folder } = action;
    busy = true;
    error = '';
    try {
      if (type === 'folder') await api.post('/admin/files/folders', { parent: path, name });
      if (type === 'rename') await api.post('/admin/files/rename', { path: paths[0], name });
      if (type === 'delete') await api.post('/admin/files/delete', { paths });
      if (type === 'move') await move(paths, folder);
      dialog.close();
      if (type !== 'folder') selected = [];
      await load(path);
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }
  const deleteText = $derived.by(() => {
    if (action?.type !== 'delete') return '';
    const chosen = entries.filter((e) => action.paths.includes(e.path));
    const books = chosen.reduce((sum, e) => sum + (e.type === 'folder' ? e.count : e.type === 'book' ? 1 : 0), 0);
    const what = chosen.length === 1 ? `„${chosen[0].name}“` : t('{0} Einträge', chosen.length);
    return t('{0} endgültig vom Container löschen?{1}', what, books ? t(' Das betrifft {0}.', books === 1 ? t('ein Buch') : t('{0} Bücher', books)) : '');
  });
  const titles = { folder: t('Neuer Ordner'), rename: t('Umbenennen'), move: t('Verschieben nach'), delete: t('Löschen') };
  const buttons = { folder: t('Anlegen'), rename: t('Umbenennen'), move: t('Verschieben'), delete: t('Löschen') };

  const size = (bytes) =>
    bytes >= 1e9
      ? `${(bytes / 1e9).toLocaleString(locale(), { maximumFractionDigits: 1 })} GB`
      : bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.ceil(bytes / 1e3)} KB`;
  function details(entry) {
    if (entry.type === 'folder') return entry.count === 1 ? t('1 Buch') : t('{0} Bücher', entry.count);
    if (entry.type === 'other') return t('{0}, kein Buch', size(entry.size));
    return [entry.size !== null && size(entry.size), entry.parts > 1 && t('{0} Teile', entry.parts), entry.page_count && t('{0} Seiten', entry.page_count)].filter(Boolean).join(', ');
  }
</script>

<div class="stack">
  <div class="row spread">
    <h1>{t('Lokale Dateien')}</h1>
    {#if data}<span class="muted">{t('{0} frei', size(data.free))}</span>{/if}
  </div>
  <p class="muted">{t('Diese Bücher liegen auf der Platte des Containers und sind auch lesbar, wenn das NAS aus ist. Jeder Ordner mit Büchern wird eine Serie.')}</p>

  <nav class="crumbs" aria-label={t('Ordnerpfad')}>
    {#each [{ name: t('Lokale Dateien'), path: '' }, ...crumbs] as crumb, i (crumb.path)}
      {#if i}<span aria-hidden="true">/</span>{/if}
      <a
        href={link(crumb.path)} aria-current={crumb.path === path ? 'page' : undefined} class={{ target: dragOver === crumb.path && crumb.path !== path }}
        ondragover={(e) => over(e, crumb.path)} ondragleave={() => (dragOver = null)} ondrop={(e) => drop(e, crumb.path)}
      >{crumb.name}</a>
    {/each}
  </nav>

  {#if missing}
    <p>{missing} <a href="#/files">{t('Zum Anfang')}</a></p>
  {:else if data}
    <div class="row tools">
      {#if selected.length}
        <strong>{t('{0} ausgewählt', selected.length)}</strong>
        <button onclick={() => ask('move', [...selected])}>{t('Verschieben')}</button>
        {#if selected.length === 1}<button onclick={() => ask('rename', [...selected])}>{t('Umbenennen')}</button>{/if}
        <button class="danger" onclick={() => ask('delete', [...selected])}>{t('Löschen')}</button>
        <button class="quiet" onclick={() => (selected = [])}>{t('Auswahl aufheben')}</button>
      {:else}
        <button class="primary" onclick={() => picker.click()}>{t('Dateien hochladen')}</button>
        {#if canPickFolders}<button onclick={() => folderPicker.click()}>{t('Ordner hochladen')}</button>{/if}
        <button onclick={() => ask('folder')}>{t('Neuer Ordner')}</button>
      {/if}
      <input
        bind:this={picker} class="picker" type="file" multiple accept={ACCEPT} tabindex="-1" aria-label={t('Dateien zum Hochladen')}
        onchange={picked}
      />
      <input bind:this={folderPicker} class="picker" type="file" webkitdirectory tabindex="-1" aria-label={t('Ordner zum Hochladen')} onchange={picked} />
    </div>

    {#if uploads.queue.length > 1}<p class="muted">{t('{0} von {1} hochgeladen', finished, uploads.queue.length)}</p>{/if}
    {#if uploads.queue.length}
      <ul class="list panel queue" aria-label={t('Uploads')}>
        {#each uploads.queue as item, n (n)}
          <li>
            <div class="row spread">
              <span class="name">{item.name}{item.images ? t(' ({0} Bilder)', item.images) : ''}</span>
              <span class={item.error ? 'error' : 'muted'}>
                {#if item.status === 'waiting'}{t('Wartet')}
                {:else if item.status === 'done'}{t('Fertig')}
                {:else if item.status === 'failed'}{item.error}
                {:else if item.progress < 1}{Math.floor(item.progress * 100)} %
                {:else}{t('Wird geprüft …')}{/if}
              </span>
            </div>
            {#if item.status === 'sending'}<progress value={item.progress} aria-label={t('Fortschritt von {0}', item.name)}></progress>{/if}
          </li>
        {/each}
      </ul>
    {/if}

    <div
      class={['files panel', { target: dragOver === path }]} role="group" aria-label={t('Inhalt des Ordners')}
      ondragover={(e) => isFiles(e) && over(e, path)} ondragleave={() => (dragOver = null)} ondrop={(e) => drop(e, path)}
    >
      {#if entries.length}
        <label class="entry all">
          <input type="checkbox" checked={allSelected} onchange={() => (selected = allSelected ? [] : entries.map((e) => e.path))} />
          <span>{t('Alle auswählen')}</span>
        </label>
        <ul>
          {#each entries as entry (entry.path)}
            <li
              class={['entry', { chosen: selected.includes(entry.path), target: dragOver === entry.path }]}
              draggable="true" ondragstart={(e) => dragStart(e, entry)} ondragend={() => { dragged = null; dragOver = null; }}
              ondragover={(e) => entry.type === 'folder' && over(e, entry.path)}
              ondragleave={() => (dragOver = null)}
              ondrop={(e) => entry.type === 'folder' && drop(e, entry.path)}
            >
              <input type="checkbox" value={entry.path} bind:group={selected} aria-label={t('{0} auswählen', entry.name)} />
              <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
                {#if entry.type === 'folder'}<path d="M3 6h7l2 2h9v11H3z" />{:else}<path d="M6 3h9l4 4v14H6zM15 3v4h4" />{/if}
              </svg>
              <div class="name">
                {#if entry.type === 'folder'}<a href={link(entry.path)} draggable="false"><strong>{entry.name}</strong></a>
                {:else if entry.type === 'book'}<a href="#/series/{entry.series_id}" draggable="false">{entry.name}</a>
                {:else}{entry.name}{/if}
                {#if entry.error}<p class="error">{tr(entry.error)}</p>{/if}
              </div>
              <span class="muted">{details(entry)}</span>
            </li>
          {/each}
        </ul>
      {:else}
        <p class="empty muted">{t('Dieser Ordner ist leer. Zieh Dateien oder ganze Ordner hierher oder lade sie hoch.')}</p>
      {/if}
    </div>
    <p class="muted hint">{t('Zieh Einträge mit der Maus auf einen Ordner oder den Pfad oben, um sie zu verschieben.')}</p>
  {/if}
</div>

<dialog bind:this={dialog} aria-labelledby="dialog-title">
  {#if action}
    <form class="stack" onsubmit={submit}>
      <h2 id="dialog-title">{titles[action.type]}</h2>
      {#if action.type === 'delete'}
        <p>{deleteText}</p>
      {:else if action.type === 'move'}
        <div class="folders" role="radiogroup" aria-label={t('Zielordner')}>
          {#each action.folders as folder (folder)}
            <label style:padding-left="{12 + 20 * (folder ? folder.split('/').length : 0)}px">
              <input type="radio" name="folder" value={folder} bind:group={action.folder} />
              <span>{folder ? folder.split('/').at(-1) : t('Lokale Dateien')}</span>
            </label>
          {/each}
        </div>
      {:else}
        <label>{t('Name')}<input bind:value={action.name} maxlength="200" required /></label>
      {/if}
      {#if error}<p class="error" role="alert">{error}</p>{/if}
      <div class="row end">
        <button type="button" onclick={() => dialog.close()}>{t('Abbrechen')}</button>
        <button class="primary" disabled={busy || (action.type === 'move' && action.folder === path)}>{buttons[action.type]}</button>
      </div>
    </form>
  {/if}
</dialog>

<style>
  .crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 6px; }
  .crumbs a { padding: 6px 8px; border-radius: 6px; overflow-wrap: anywhere; }
  .crumbs a[aria-current] { font-weight: 700; text-decoration: none; }
  .tools { min-height: 42px; }
  .picker { position: absolute; width: 1px; height: 1px; min-height: 0; opacity: 0; pointer-events: none; }
  .queue { padding: 8px 20px; max-height: 40vh; overflow: auto; }
  progress { width: 100%; margin-top: 8px; accent-color: var(--accent); }
  .files { padding: 0; }
  .target { outline: 3px solid var(--accent); outline-offset: -3px; }
  ul { list-style: none; margin: 0; padding: 0; }
  .entry { display: flex; align-items: center; gap: 12px; padding: 10px 16px; border-top: 1px solid var(--line); }
  .entry.all { border-top: 0; color: var(--muted); }
  .entry.chosen { background: color-mix(in srgb, var(--accent) 12%, transparent); }
  input[type='checkbox'], input[type='radio'] { width: 20px; height: 20px; min-height: 0; margin: 0; flex: none; accent-color: var(--accent); }
  svg { flex: none; fill: none; stroke: var(--muted); stroke-width: 1.8; stroke-linejoin: round; }
  .name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .name a:not(:hover) { text-decoration: none; }
  .entry .muted { text-align: right; }
  .empty { padding: 48px 20px; text-align: center; }
  dialog { width: min(460px, calc(100vw - 32px)); padding: 24px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); color: var(--ink); }
  dialog::backdrop { background: #0009; }
  dialog p { overflow-wrap: anywhere; }
  .folders { max-height: 50vh; overflow: auto; border: 1px solid var(--line); border-radius: 6px; }
  .folders label { display: flex; align-items: center; gap: 10px; min-height: 42px; padding-right: 12px; color: var(--ink); cursor: pointer; }
  .folders label:has(:checked) { background: color-mix(in srgb, var(--accent) 12%, transparent); }
  .folders span { min-width: 0; overflow-wrap: anywhere; }
  .end { justify-content: flex-end; }
  @media (hover: none) { .hint { display: none; } }
  @media (max-width: 600px) {
    .entry { flex-wrap: wrap; padding: 10px 12px; }
    li.entry .name { flex-basis: calc(100% - 100px); }
    li.entry > .muted { flex-basis: 100%; text-align: left; padding-left: 68px; margin-top: -8px; }
  }
</style>

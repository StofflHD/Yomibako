<script>
  import { api } from './api.js';
  import { toast } from './state.svelte.js';
  import { addFiles, uploads } from './uploads.svelte.js';

  const TYPES = /\.(cbz|cbr|zip|rar)$/i;
  let stored = $state(null);
  let series = $state('');
  let dragging = $state(false);

  $effect(() => {
    uploads.finished; // nach jedem fertigen Upload neu laden
    api.get('/admin/uploads').then((result) => (stored = result));
  });

  function choose(files) {
    // Vorab prüfen: Das erspart das Übertragen großer Dateien, die der Server ablehnt.
    const accepted = [];
    let free = stored?.free ?? Infinity;
    for (const file of files) {
      const path = series.trim() ? `${series.trim()}/${file.name}` : file.name;
      if (!TYPES.test(file.name)) toast(`${file.name}: Nur CBZ, CBR, ZIP und RAR lassen sich hochladen.`);
      else if (stored?.books.some((b) => b.path === path)) toast(`${file.name} gibt es schon.`);
      else if (file.size > free) toast(`${file.name}: Dafür ist nicht genug Platz frei.`);
      else {
        accepted.push(file);
        free -= file.size;
      }
    }
    addFiles(accepted, series.trim());
  }
  function drop(event) {
    event.preventDefault();
    dragging = false;
    choose(event.dataTransfer.files);
  }
  async function remove(book) {
    if (!confirm(`${book.path} vom Container löschen?`)) return;
    await api.delete(`/admin/uploads/${book.id}`);
    stored = await api.get('/admin/uploads');
  }
  const size = (bytes) =>
    bytes >= 1e9 ? `${(bytes / 1e9).toLocaleString('de-DE', { maximumFractionDigits: 1 })} GB` : `${Math.ceil(bytes / 1e6)} MB`;
</script>

<section class="panel stack">
  <div class="row spread">
    <h2>Hochladen</h2>
    {#if stored}<span class="muted">{size(stored.free)} frei</span>{/if}
  </div>
  <p class="muted">Dateien landen auf der Platte des Containers und sind auch lesbar, wenn das NAS aus ist.</p>
  <label>Serie (leer lassen, wenn jede Datei eine eigene Serie ist)
    <input bind:value={series} maxlength="200" />
  </label>
  <label
    class={['drop', { dragging }]}
    ondragover={(e) => { e.preventDefault(); dragging = true; }}
    ondragleave={() => (dragging = false)}
    ondrop={drop}
  >
    <strong>Dateien auswählen oder hierher ziehen</strong>
    <span>CBZ, CBR, ZIP oder RAR</span>
    <input
      type="file" multiple accept=".cbz,.cbr,.zip,.rar"
      onchange={(e) => { choose(e.currentTarget.files); e.currentTarget.value = ''; }}
    />
  </label>

  {#if uploads.queue.length}
    <ul class="list">
      {#each uploads.queue as item, n (n)}
        <li>
          <div class="row spread">
            <span class="name">{item.name}</span>
            <span class={item.error ? 'error' : 'muted'}>
              {#if item.status === 'waiting'}Wartet
              {:else if item.status === 'done'}Fertig
              {:else if item.status === 'failed'}{item.error}
              {:else if item.progress < 1}{Math.floor(item.progress * 100)} %
              {:else}Wird geprüft …{/if}
            </span>
          </div>
          {#if item.status === 'sending'}<progress value={item.progress} aria-label="Fortschritt von {item.name}"></progress>{/if}
        </li>
      {/each}
    </ul>
  {/if}

  {#if stored?.books.length}
    <div>
      <h3>Auf dem Container</h3>
      <ul class="list">
        {#each stored.books as book (book.id)}
          <li class="row spread">
            <div class="name">
              <a href="#/series/{book.series_id}">{book.path}</a>
              <p class="muted">{size(book.size)}</p>
              {#if book.error}<p class="error">{book.error}</p>{/if}
            </div>
            <button class="quiet danger" onclick={() => remove(book)} aria-label="{book.path} löschen">Löschen</button>
          </li>
        {/each}
      </ul>
    </div>
  {/if}
</section>

<style>
  .drop {
    position: relative; justify-items: center; padding: 28px 16px; text-align: center;
    border: 2px dashed var(--line); border-radius: 8px; cursor: pointer;
  }
  .drop:hover, .dragging { border-color: var(--accent); }
  .drop:focus-within { outline: 3px solid var(--accent); outline-offset: 2px; }
  .drop strong { color: var(--ink); font-size: 1rem; }
  .drop input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
  .name { min-width: 0; flex: 1 1 200px; overflow-wrap: anywhere; }
  progress { width: 100%; margin-top: 8px; accent-color: var(--accent); }
  h3 { font-size: 1rem; }
</style>

<script>
  // Der Browser gibt je Auswahl nur einen Ordner her. Hier kommen mehrere zusammen,
  // und aus einem Sammelordner lassen sich einzelne Unterordner aussuchen.
  import { chosen, clash, pick, readDrop } from './folder.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let { onupload } = $props();

  let input = $state();
  let dialog = $state();
  let picks = $state([]);
  let error = $state('');
  const books = (n) => (n === 1 ? t('1 Buch') : t('{0} Bücher', n));
  const total = $derived(picks.flatMap((p) => p.groups).reduce((sum, g) => sum + (g.on ? g.count : 0), 0));

  function add(found) {
    const fresh = pick(found);
    error = fresh.length ? '' : t('Hier ist nichts zum Hochladen dabei. Es gehen CBZ, CBR, CB7, ZIP, RAR, 7Z, PDF und Ordner mit Bildern.');
    if (!fresh.length && !dialog.open) return toast(error);
    // Denselben Ordner noch einmal gewählt: nicht doppelt aufführen.
    const same = (a, b) => a.name === b.name && a.files.length === b.files.length && a.files[0].path === b.files[0].path;
    picks = [...picks.filter((old) => !fresh.some((p) => same(old, p))), ...fresh];
    if (!dialog.open) dialog.showModal();
  }
  function picked(event) {
    const files = [...event.currentTarget.files];
    event.currentTarget.value = '';
    if (files.length) add(files.map((file) => ({ file, path: file.webkitRelativePath || file.name })));
  }
  async function drop(event) {
    event.preventDefault();
    add((await readDrop(event.dataTransfer)).filter(({ path }) => path.includes('/')));
  }
  function submit(event) {
    event.preventDefault();
    const found = chosen(picks);
    const twice = clash(found);
    if (twice) return void (error = t('„{0}“ käme zweimal vor. Gib einem der Ordner einen anderen Namen.', twice));
    dialog.close();
    onupload(found);
  }
  // Dieselben Regeln wie auf dem Server
  const ALLOWED = String.raw`(?!\s*([.@]|#recycle|__MACOSX\s*$))[^\/\\]*[^\/\\\s][^\/\\]*`;
  const focus = (node) => node.select();
  function done(item) {
    item.as = item.as.trim() || item.name;
    item.editing = false;
  }
</script>

{#snippet title(item, strong)}
  {#if item.editing}
    <input
      class="title" bind:value={item.as} {@attach focus} maxlength="200" pattern={ALLOWED} aria-label={t('Neuer Name für {0}', item.name)}
      title={t('Ohne Schrägstrich und nicht mit Punkt oder @ am Anfang')}
      onblur={(e) => e.currentTarget.checkValidity() && done(item)}
      onkeydown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (e.currentTarget.reportValidity()) done(item); } }}
    />
  {:else}
    {#if strong}<strong>{item.as}</strong>{:else}<span>{item.as}</span>{/if}
  {/if}
{/snippet}
{#snippet pencil(item)}
  <button type="button" class="quiet" aria-label={t('{0} umbenennen', item.as)} title={t('Umbenennen')} onclick={() => { item.editing = true; error = ''; }}>
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M4 20l1-4L16 5l3 3L8 19z" /></svg>
  </button>
{/snippet}

<button onclick={() => input.click()}>{t('Ordner hochladen')}</button>
<input bind:this={input} type="file" webkitdirectory multiple tabindex="-1" aria-label={t('Ordner zum Hochladen')} onchange={picked} />

<dialog bind:this={dialog} aria-labelledby="folder-upload" onclose={() => (picks = [])} ondragover={(e) => e.preventDefault()} ondrop={drop}>
  <form class="stack" onsubmit={submit}>
    <h2 id="folder-upload">{t('Ordner hochladen')}</h2>
    <div class="picks">
      {#each picks as p, i (p)}
        {@const on = p.groups.filter((g) => g.on).length}
        {@const nested = p.groups.some((g) => g.name)}
        <section aria-label={p.name}>
          <div class="head">
            <label>
              <input type="checkbox" checked={on === p.groups.length} indeterminate={on > 0 && on < p.groups.length} onchange={(e) => p.groups.forEach((g) => (g.on = e.currentTarget.checked))} />
              {@render title(p, true)}
            </label>
            {#if !nested}<span class="muted">{books(p.groups[0].count)}</span>{/if}
            {@render pencil(p)}
            <button type="button" class="quiet" aria-label={t('{0} aus der Auswahl nehmen', p.name)} onclick={() => picks.splice(i, 1)}>✕</button>
          </div>
          {#if nested}
            <ul>
              {#each p.groups as group (group.name)}
                <li class="head">
                  <label>
                    <input type="checkbox" bind:checked={group.on} />
                    {#if group.name}{@render title(group)}{:else}<span>{t('Dateien direkt darin')}</span>{/if}
                  </label>
                  <span class="muted">{books(group.count)}</span>
                  {#if group.name}{@render pencil(group)}{/if}
                </li>
              {/each}
            </ul>
            <label class="keep"><input type="checkbox" bind:checked={p.keep} /><span>{t('Ordner „{0}“ selbst mit anlegen', p.as)}</span></label>
          {/if}
        </section>
      {:else}
        <p class="muted">{t('Noch kein Ordner ausgewählt.')}</p>
      {/each}
    </div>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <div><button type="button" onclick={() => input.click()}>{t('Weiteren Ordner wählen')}</button></div>
    <p class="muted hint">{t('Mehrere Ordner auf einmal kannst du aus dem Dateimanager hierher ziehen.')}</p>
    <div class="row end">
      <button type="button" onclick={() => dialog.close()}>{t('Abbrechen')}</button>
      <button class="primary" disabled={!total}>{t('Hochladen')}{total ? ` (${books(total)})` : ''}</button>
    </div>
  </form>
</dialog>

<style>
  input[type='file'] { position: absolute; width: 1px; height: 1px; min-height: 0; opacity: 0; pointer-events: none; }
  input[type='checkbox'] { width: 20px; height: 20px; min-height: 0; margin: 0; flex: none; accent-color: var(--accent); }
  dialog { width: min(560px, calc(100vw - 32px)); padding: 24px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); color: var(--ink); }
  dialog::backdrop { background: #0009; }
  .picks { max-height: 40vh; overflow: auto; border: 1px solid var(--line); border-radius: 6px; }
  .picks > p { padding: 14px; }
  section + section { border-top: 1px solid var(--line); }
  .head { display: flex; align-items: center; gap: 10px; padding-right: 4px; }
  .head > label { flex: 1; min-width: 0; }
  label { display: flex; align-items: center; gap: 10px; min-height: 42px; padding: 0 12px; color: var(--ink); font-size: 1rem; cursor: pointer; }
  label span, strong { min-width: 0; overflow-wrap: anywhere; }
  .head .muted { flex: none; }
  .head button { flex: none; padding: 0 12px; }
  .title { flex: 1; min-width: 0; min-height: 36px; }
  svg { fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linejoin: round; }
  ul { list-style: none; margin: 0; padding: 0 0 0 24px; }
  .keep { border-top: 1px dashed var(--line); }
  .end { justify-content: flex-end; }
  @media (hover: none) { .hint { display: none; } }
</style>

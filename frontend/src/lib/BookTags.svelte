<script>
  // Angaben zu einem oder mehreren Büchern ändern, in Dateien schreiben, Dateien danach benennen.
  import { api } from './api.js';
  import { mainFields, moreFields, NUMERIC } from './fields.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let { series, book = null, onchange } = $props();

  let books = $state(null);
  let form = $state({});
  let before = {};
  let busy = $state('');
  let error = $state('');

  const several = $derived(books?.length > 1);
  const changed = $derived(Object.keys(form).filter((key) => form[key] !== before[key]));
  const edited = $derived(books?.some((b) => b.edited));
  const writable = $derived(books?.filter((b) => b.writable && Object.keys(b.info).length) ?? []);
  const renamable = $derived(books?.filter((b) => b.new_name) ?? []);
  // Nummer und Titel sind bei jedem Buch anders.
  const main = $derived(mainFields().filter(([key]) => !several || !['title', 'number'].includes(key)));

  async function load() {
    const all = await api.get(`/admin/series/${series}/tags`);
    books = book ? all.filter((b) => b.id === book) : all;
    before = {};
    for (const [key] of [...mainFields(), ...moreFields(), ['summary'], ['notes']]) {
      const values = new Set(books.map((b) => b.info[key] ?? ''));
      before[key] = values.size === 1 ? [...values][0] : '';
    }
    form = { ...before };
  }
  const differs = (key) => several && new Set(books.map((b) => b.info[key] ?? '')).size > 1;
  const hint = (key) => (differs(key) ? t('verschieden') : undefined);

  async function run(label, action) {
    busy = label;
    error = '';
    try {
      await action();
    } catch (e) {
      error = e.message;
    }
    await load().catch((e) => (error ||= e.message));
    busy = '';
    onchange();
  }
  load().catch((e) => (error = e.message));

  function save(event) {
    event.preventDefault();
    const values = Object.fromEntries(changed.map((key) => [key, String(form[key] ?? '')]));
    run(t('Speichert …'), async () => {
      await api.patch('/admin/tags', { books: books.map((b) => b.id), values });
      toast(t('Gespeichert.'));
    });
  }
  function reset() {
    if (!confirm(t('Eigene Angaben verwerfen und wieder die aus der Datei zeigen?'))) return;
    run(t('Speichert …'), () => api.patch('/admin/tags', { books: books.map((b) => b.id), values: null }));
  }
  const each = (list, label, action) => run(label, async () => {
    for (const [n, entry] of list.entries()) {
      busy = t('{0} von {1} …', n + 1, list.length);
      await action(entry);
    }
    toast(t('Fertig.'));
  });
  const write = () => each(writable, t('Schreibt …'), (b) => api.post(`/admin/books/${b.id}/tags/write`));
  function rename() {
    const list = renamable.slice(0, 10).map((b) => `${b.file} → ${b.new_name}`);
    if (renamable.length > 10) list.push('…');
    if (confirm(`${t('So umbenennen?')}\n\n${list.join('\n')}`)) each(renamable, t('Benennt um …'), (b) => api.post(`/admin/books/${b.id}/tags/rename`));
  }
</script>

{#snippet field([key, label])}
  <label>{label}<input bind:value={form[key]} maxlength="5000" placeholder={hint(key)} inputmode={NUMERIC.has(key) ? 'numeric' : undefined} /></label>
{/snippet}

{#if books}
  <form class="stack" onsubmit={save}>
    {#if several}<p class="muted">{t('Gilt für alle {0} Bücher der Serie. Nur geänderte Felder werden übernommen.', books.length)}</p>
    {:else if books[0]}<p class="muted">{books[0].file}</p>{/if}
    <div class="fields">{#each main as entry (entry[0])}{@render field(entry)}{/each}</div>
    <label>{t('Beschreibung')}<textarea bind:value={form.summary} maxlength="5000" rows="5" placeholder={hint('summary')}></textarea></label>
    <details>
      <summary>{t('Weitere Angaben')}</summary>
      <div class="fields">{#each moreFields() as entry (entry[0])}{@render field(entry)}{/each}</div>
      <label>{t('Notizen')}<textarea bind:value={form.notes} maxlength="5000" rows="2" placeholder={hint('notes')}></textarea></label>
    </details>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <div class="row">
      <button class="primary" disabled={!!busy || !changed.length}>{busy || t('Speichern')}</button>
      {#if writable.length}<button type="button" onclick={write} disabled={!!busy || !!changed.length}>{writable.length === 1 ? t('In die Datei schreiben') : t('In {0} Dateien schreiben', writable.length)}</button>{/if}
      {#if renamable.length}<button type="button" onclick={rename} disabled={!!busy || !!changed.length}>{renamable.length === 1 ? t('Datei danach benennen') : t('{0} Dateien danach benennen', renamable.length)}</button>{/if}
      {#if edited}<button type="button" class="quiet danger" onclick={reset} disabled={!!busy}>{t('Zurücksetzen')}</button>{/if}
    </div>
    <p class="muted">
      {#if books.some((b) => b.local)}{t('Gespeichert wird in Yomibako. Erst „In die Datei schreiben“ ändert die CBZ selbst, und nur im lokalen Ordner.')}
      {:else}{t('Gespeichert wird in Yomibako. Die Dateien auf dem NAS bleiben unverändert.')}{/if}
    </p>
  </form>
{:else if error}<p class="error" role="alert">{error}</p>{/if}

<style>
  .fields { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 14px; align-items: end; }
  label input { width: 100%; }
  summary { cursor: pointer; font-weight: 600; }
  details[open] > * + * { margin-top: 14px; }
</style>

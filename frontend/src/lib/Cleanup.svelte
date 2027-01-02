<script>
  import { api } from './api.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let { running, oncheck } = $props();
  let data = $state(null);
  let picked = $state([]);
  let error = $state('');
  let busy = $state(false);

  const key = (group) => `${group.state}-${group.id}`;
  const gone = $derived(data?.series.filter((group) => group.state === 'gone') ?? []);
  const offline = $derived(data?.series.filter((group) => group.state === 'offline') ?? []);
  const chosen = $derived(data?.series.filter((group) => picked.includes(key(group))) ?? []);
  const books = $derived(chosen.flatMap((group) => group.books));

  async function load() {
    data = await api.get('/admin/cleanup');
    // Was nur gerade nicht erreichbar ist, wird nie von selbst angekreuzt.
    picked = data.series.filter((group) => group.state === 'gone').map(key);
  }
  $effect(() => {
    if (!running) load(); // beim Öffnen und nach jedem Scan
  });

  async function check() {
    await oncheck();
    if (!running) await load(); // so schnell fertig, dass sich `running` nicht geändert hat
  }

  const count = (n) => (n === 1 ? t('1 Buch') : t('{0} Bücher', n));
  const all = (groups) => groups.every((group) => picked.includes(key(group)));
  function toggle(groups) {
    const keys = groups.map(key);
    picked = all(groups) ? picked.filter((k) => !keys.includes(k)) : [...new Set([...picked, ...keys])];
  }
  async function remove() {
    const away = chosen.some((group) => group.state === 'offline');
    const question = [
      t('{0} aus Yomibako entfernen?', count(books.length)),
      t('Lesestände und Lesezeichen dieser Bücher gehen bei allen verloren. Dateien werden nicht gelöscht.'),
      ...(away ? [t('Achtung: Der Medienordner ist gerade nicht erreichbar. Kommt er zurück, erscheinen die Bücher wieder, aber ohne Lesestand.')] : []),
    ];
    if (!confirm(question.join('\n\n'))) return;
    [busy, error] = [true, ''];
    try {
      const { removed } = await api.post('/admin/cleanup', { ids: books.map((book) => book.id), offline: away });
      toast(t('{0} entfernt', count(removed)));
    } catch (e) {
      error = e.message;
    }
    busy = false;
    await load();
  }
</script>

{#snippet groups(list)}
  <label class="pick"><input type="checkbox" checked={all(list)} onchange={() => toggle(list)} />{t('Alle auswählen')}</label>
  <ul class="list found">
    {#each list as group (key(group))}
      <li>
        <label class="pick">
          <input type="checkbox" value={key(group)} bind:group={picked} />
          <span><strong>{group.title}</strong> <span class="muted">{count(group.books.length)}{#if group.books.some((book) => book.used)}, {t('Lesestand vorhanden')}{/if}</span></span>
        </label>
        <details>
          <summary>{t('Dateien anzeigen')}</summary>
          {#each group.books as book (book.id)}<p><code>{book.path}</code></p>{/each}
        </details>
      </li>
    {/each}
  </ul>
{/snippet}

{#if data}
  <section class="panel stack" aria-label={t('Bereinigen')}>
    <div class="row spread">
      <h2>{t('Bereinigen')}</h2>
      <button onclick={check} disabled={running || busy}>{running ? t('Scan läuft …') : t('Jetzt prüfen')}</button>
    </div>
    <p class="muted">{t('Entfernt Mangas und Comics aus Yomibako, die nicht mehr verfügbar sind. Dateien löscht das nicht.')}</p>
    {#if gone.length}
      <h3>{t('Datei nicht mehr da')}</h3>
      {@render groups(gone)}
    {/if}
    {#if offline.length}
      <h3>{t('Medienordner nicht erreichbar')}</h3>
      <p class="error">{t('Vielleicht ist nur das NAS aus. Entferne diese Bücher nur, wenn es den Ordner so nicht mehr gibt.')}</p>
      {@render groups(offline)}
    {/if}
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    {#if data.series.length}
      <div><button class="danger" onclick={remove} disabled={!books.length || busy || running}>{t('Auswahl entfernen ({0})', books.length)}</button></div>
    {:else}<p>{t('Alle Bücher sind verfügbar.')}</p>{/if}
  </section>
{/if}

<style>
  h3 { font-size: 1rem; }
  .pick { display: flex; gap: 10px; align-items: center; color: var(--ink); font-size: 1rem; }
  .pick input { min-height: 0; width: 20px; height: 20px; flex: none; margin: 0; }
  .found { max-height: 50vh; overflow: auto; }
  details { margin: 4px 0 0 30px; }
  summary { cursor: pointer; color: var(--muted); font-size: 0.9rem; }
  code { overflow-wrap: anywhere; font-size: 0.85rem; }
</style>

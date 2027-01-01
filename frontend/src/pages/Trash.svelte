<script>
  import { api } from '../lib/api.js';
  import { locale, t } from '../lib/i18n.svelte.js';
  import { size } from '../lib/size.js';
  import { toast } from '../lib/state.svelte.js';

  let data = $state(null);
  let selected = $state([]);
  let error = $state('');
  let busy = $state(false);
  const entries = $derived(data?.entries ?? []);
  const all = $derived(entries.length > 0 && selected.length === entries.length);

  async function load() {
    data = await api.get('/admin/trash');
    selected = selected.filter((id) => data.entries.some((e) => e.id === id));
  }
  load();

  async function run(action, done) {
    busy = true;
    error = '';
    try {
      await action();
      toast(done);
    } catch (e) {
      error = e.message;
    }
    await load();
    busy = false;
  }
  const restore = () => run(() => api.post('/admin/trash/restore', { ids: selected }), t('Wiederhergestellt.'));
  function remove(ids) {
    const chosen = entries.filter((e) => ids.includes(e.id));
    const what = chosen.length === 1 ? `„${chosen[0].name}“` : t('{0} Einträge', chosen.length);
    if (!confirm(t('{0} endgültig löschen? Das lässt sich nicht rückgängig machen.', what))) return;
    run(() => api.post('/admin/trash/delete', { ids }), t('Endgültig gelöscht.'));
  }
  const date = (seconds) => new Date(seconds * 1000).toLocaleDateString(locale(), { dateStyle: 'medium' });
  const origin = (path) => path.split('/').slice(0, -1).join(' / ') || t('Lokale Dateien');
</script>

<div class="stack">
  <p><a href="#/files">{t('Zurück zu den Dateien')}</a></p>
  <div class="row spread">
    <h1>{t('Papierkorb')}</h1>
    {#if entries.length}<span class="muted">{t('{0} belegt', size(data.size))}</span>{/if}
  </div>
  <p class="muted">{t('Gelöschtes bleibt {0} Tage hier und belegt so lange Platz. Lesestände und Lesezeichen kommen beim Wiederherstellen zurück.', data?.days ?? 30)}</p>
  {#if error}<p class="error" role="alert">{error}</p>{/if}

  {#if entries.length}
    <div class="row tools">
      {#if selected.length}
        <strong>{t('{0} ausgewählt', selected.length)}</strong>
        <button class="primary" disabled={busy} onclick={restore}>{t('Wiederherstellen')}</button>
        <button class="danger" disabled={busy} onclick={() => remove(selected)}>{t('Endgültig löschen')}</button>
      {:else}
        <button class="danger" disabled={busy} onclick={() => remove(entries.map((e) => e.id))}>{t('Papierkorb leeren')}</button>
      {/if}
    </div>
    <div class="files panel" role="group" aria-label={t('Inhalt des Papierkorbs')}>
      <label class="entry"><input type="checkbox" checked={all} onchange={() => (selected = all ? [] : entries.map((e) => e.id))} /><span class="muted">{t('Alle auswählen')}</span></label>
      <ul>
        {#each entries as entry (entry.id)}
          <li>
            <label class="entry">
              <input type="checkbox" value={entry.id} bind:group={selected} />
              <span class="name">
                <strong>{entry.name}</strong>
                <span class="muted">{t('aus {0}', origin(entry.path))}</span>
              </span>
              <span class="muted facts">
                {[entry.folder && entry.count > 0 && (entry.count === 1 ? t('1 Buch') : t('{0} Bücher', entry.count)), size(entry.size)].filter(Boolean).join(', ')}<br />
                {t('bis {0}', date(entry.expires_at))}
              </span>
            </label>
          </li>
        {/each}
      </ul>
    </div>
  {:else if data}<p class="panel empty muted">{t('Der Papierkorb ist leer.')}</p>{/if}
</div>

<style>
  .tools { min-height: 42px; }
  .files { padding: 0; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { border-top: 1px solid var(--line); }
  .entry { display: flex; align-items: center; gap: 12px; padding: 10px 16px; color: var(--ink); font-size: 1rem; cursor: pointer; }
  li .entry:has(:checked) { background: color-mix(in srgb, var(--accent) 12%, transparent); }
  input { width: 20px; height: 20px; min-height: 0; margin: 0; flex: none; accent-color: var(--accent); }
  .name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .name .muted { display: block; }
  .facts { flex: none; text-align: right; }
  .empty { padding: 48px 20px; text-align: center; }
</style>

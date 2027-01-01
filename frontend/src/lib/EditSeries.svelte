<script>
  // Titel, Autor, Leserichtung, Beschreibung und Cover von Hand ändern.
  import { untrack } from 'svelte';
  import { api } from './api.js';
  import { language, t } from './i18n.svelte.js';
  let { series, onchange } = $props();

  // Bearbeitet wird die Beschreibung in der eingestellten Sprache.
  const summary = language() === 'de' ? 'summary_de' : 'summary';
  const before = untrack(() => ({ title: series.title, writer: series.writer, direction: series.direction ?? '', [summary]: series[summary] }));
  let form = $state({ ...before });
  let busy = $state(false);
  let error = $state('');
  let input = $state();

  async function run(action) {
    busy = true;
    error = '';
    try {
      await action();
      await onchange();
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }
  function save(event) {
    event.preventDefault();
    const changed = Object.fromEntries(Object.entries(form).filter(([key, value]) => value !== before[key]));
    run(async () => {
      if (Object.keys(changed).length) await api.patch(`/admin/series/${series.id}`, changed);
    });
  }
  function upload() {
    const [file] = input.files;
    if (file) run(() => api.upload(`/admin/series/${series.id}/cover`, file));
    input.value = '';
  }
</script>

<form class="stack" onsubmit={save}>
  <label>{t('Titel')}<input bind:value={form.title} maxlength="300" /></label>
  <label>{t('Autor')}<input bind:value={form.writer} maxlength="300" /></label>
  <label>{t('Leserichtung')}
    <select bind:value={form.direction}>
      <option value="">{t('Automatisch')}</option>
      <option value="rtl">{t('Rechts nach links')}</option>
      <option value="ltr">{t('Links nach rechts')}</option>
    </select>
  </label>
  <label>{t('Beschreibung')}<textarea bind:value={form[summary]} maxlength="20000" rows="9"></textarea></label>
  <p class="muted">{t('Ein leeres Feld stellt die automatische Angabe wieder her. Deine Dateien bleiben unverändert.')}</p>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  <div class="row">
    <button class="primary" disabled={busy}>{t('Speichern')}</button>
    <button type="button" onclick={() => input.click()} disabled={busy}>{t('Cover hochladen')}</button>
    {#if series.own_cover}
      <button type="button" class="quiet danger" onclick={() => run(() => api.delete(`/admin/series/${series.id}/cover`))} disabled={busy}>{t('Eigenes Cover entfernen')}</button>
    {/if}
  </div>
  <input bind:this={input} type="file" accept="image/*" hidden onchange={upload} aria-label={t('Cover-Datei')} />
</form>

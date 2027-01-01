<script>
  // Ordnet alle Comics ohne Angaben zu: automatisch, was sicher ist, den Rest von Hand.
  import { onDestroy } from 'svelte';
  import { api } from '../lib/api.js';
  import ComicMatch from '../lib/ComicMatch.svelte';
  import { matchAlone } from '../lib/comicvine.js';
  import { t } from '../lib/i18n.svelte.js';
  import { toast } from '../lib/state.svelte.js';
  import { translateMissing } from '../lib/translator.svelte.js';

  let open = $state(null);
  let error = $state('');
  let running = $state(null); // Titel der Serie, die gerade dran ist
  let stopping = $state(false);
  let report = $state([]);
  const series = $derived(open?.[0]);
  const load = () => api.get('/admin/comicvine').then((data) => (open = data.open), (e) => (error = e.message));
  load();
  onDestroy(() => (stopping = true));

  async function automatic() {
    stopping = false;
    error = '';
    report = [];
    try {
      for (const entry of [...open]) {
        if (stopping) break;
        running = entry.title;
        const result = await matchAlone(entry.id);
        if (result) open = open.filter((s) => s.id !== entry.id);
        report.push({ ...entry, ...result });
      }
    } catch (e) {
      error = e.message;
    }
    running = null;
    translateMissing();
  }
  const next = () => (open = open.slice(1));
  async function none() {
    await api.put(`/admin/comicvine/${series.id}`, { volume_id: null });
    next();
  }
  function done() {
    toast(t('{0} zugeordnet.', series.title));
    next();
  }
</script>

<div class="stack page">
  <p><a href="#/admin">{t('Zur Verwaltung')}</a></p>
  <h1>{t('Comics zuordnen')}</h1>
  {#if open?.length}
    <section class="panel stack" aria-label={t('Automatisch')}>
      <p>{t('Automatisch übernimmt Yomibako nur, wo Name, Nummer und Cover passen. Den Rest ordnest du darunter selbst zu.')}</p>
      <div class="row">
        {#if running !== null}<button onclick={() => (stopping = true)} disabled={stopping}>{t('Anhalten')}</button><span role="status">{running}</span>
        {:else}<button class="primary" onclick={automatic}>{open.length === 1 ? t('1 Comic automatisch zuordnen') : t('{0} Comics automatisch zuordnen', open.length)}</button>{/if}
      </div>
      <p class="muted">{t('Comic Vine erlaubt etwa 200 Abfragen in der Stunde. Jedes Heft braucht eine; bei vielen Heften geht es später weiter.')}</p>
    </section>
  {/if}
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if report.length}
    <ul class="list">
      {#each report as entry (entry.id)}
        <li><a href="#/series/{entry.id}">{entry.title}</a>{' '}<span class="muted">{entry.matched ? t('{0} von {1} Büchern zugeordnet', entry.matched, entry.total) : t('nichts Sicheres gefunden')}</span></li>
      {/each}
    </ul>
  {/if}
  {#if running !== null}<!-- währenddessen nicht von Hand -->
  {:else if series}
    <section class="panel stack">
      <h2>{series.title}</h2>
      {#key series.id}<ComicMatch {series} onchange={done} />{/key}
      <div class="row">
        <button onclick={next}>{t('Später')}</button>
        <button onclick={none}>{t('Keiner passt')}</button>
      </div>
    </section>
  {:else if open}<p>{t('Es gibt keine Comics ohne Zuordnung.')}</p>{/if}
</div>

<style>
  .page { max-width: 760px; }
</style>

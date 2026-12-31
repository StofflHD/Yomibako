<script>
  // Geht alle Serien ohne Zuordnung nacheinander durch.
  import { api } from '../lib/api.js';
  import Match from '../lib/Match.svelte';
  import { toast } from '../lib/state.svelte.js';

  let open = $state(null);
  let total = $state(0);
  const series = $derived(open?.[0]);
  api.get('/admin/metadata').then((data) => {
    open = data.open;
    total = open.length;
  });
  const next = () => (open = open.slice(1));
  async function none() {
    await api.put(`/admin/metadata/${series.id}`, { anilist_id: null });
    next();
  }
  function done() {
    toast(`${series.title} zugeordnet.`);
    next();
  }
</script>

<div class="stack page">
  <p><a href="#/admin">Zur Verwaltung</a></p>
  <h1>Serien zuordnen</h1>
  {#if series}
    <section class="panel stack">
      <div class="row spread">
        <h2>{series.title}</h2>
        <span class="muted">{total - open.length + 1} von {total}</span>
      </div>
      {#key series.id}<Match {series} onchange={done} />{/key}
      <div class="row">
        <button onclick={next}>Später</button>
        <button onclick={none}>Keiner passt</button>
      </div>
    </section>
    <p class="muted">„Später“ zeigt die Serie beim nächsten Mal wieder, „Keiner passt“ nicht mehr. Auf der Seite der Serie kannst du beides jederzeit ändern.</p>
  {:else if open}<p>{total ? 'Fertig, das war die letzte Serie.' : 'Es gibt keine Serien ohne Zuordnung.'}</p>{/if}
</div>

<style>
  .page { max-width: 760px; }
</style>

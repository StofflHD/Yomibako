<script>
  // Mangas und Comics getrennt untereinander, für Startseite und Bibliothek.
  import { t } from './i18n.svelte.js';
  import Grid from './Grid.svelte';
  import SeriesCover from './SeriesCover.svelte';
  let { mangas, comics } = $props();
</script>

<div class="stack kinds">
  {#each [[t('Mangas'), mangas], [t('Comics'), comics]] as [name, entries] (name)}
    {#if entries.length}
      <section class="stack" aria-label={name}>
        <h2>{name}</h2>
        <Grid>{#each entries as series (series.id)}<SeriesCover {series} />{/each}</Grid>
      </section>
    {/if}
  {/each}
</div>

<style>
  .kinds { gap: 36px; }
</style>

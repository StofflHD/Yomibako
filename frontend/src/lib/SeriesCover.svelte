<script>
  import Cover from './Cover.svelte';
  let { series } = $props();
</script>

<Cover
  href="#/series/{series.id}"
  id={series.cover_id}
  version={series.version}
  title={series.title}
  subtitle={series.book_count > 1 ? `${series.read_count} von ${series.book_count} gelesen` : ''}
  available={series.available}
  done={series.read_count === series.book_count}
/>

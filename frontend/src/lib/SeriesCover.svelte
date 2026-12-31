<script>
  import { t } from './i18n.svelte.js';
  import { seriesCoverUrl } from './api.js';
  import Cover from './Cover.svelte';
  let { series } = $props();
</script>

<Cover
  href="#/series/{series.id}"
  src={series.art && seriesCoverUrl(series.id, series.art)}
  id={series.cover_id}
  version={series.version}
  title={series.title}
  subtitle={series.book_count > 1 ? t('{0} von {1} gelesen', series.read_count, series.book_count) : ''}
  available={series.available}
  fresh={series.fresh ? t('{0} neu', series.fresh) : ''}
  done={series.read_count === series.book_count}
/>

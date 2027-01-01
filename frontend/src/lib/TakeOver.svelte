<script>
  import { t } from './i18n.svelte.js';
  // Was dieser Browser ohne Anmeldung gemerkt hat, in Worten.
  let { browser } = $props();
  const parts = $derived([
    browser.books && (browser.books === 1 ? t('ein Buch') : t('{0} Bücher', browser.books)),
    browser.bookmarks && (browser.bookmarks === 1 ? t('ein Lesezeichen') : t('{0} Lesezeichen', browser.bookmarks)),
    browser.favorites && (browser.favorites === 1 ? t('ein Favorit') : t('{0} Favoriten', browser.favorites)),
    browser.hidden_series && (browser.hidden_series === 1 ? t('eine ausgeblendete Serie') : t('{0} ausgeblendete Serien', browser.hidden_series)),
    browser.lists && (browser.lists === 1 ? t('eine Leseliste') : t('{0} Leselisten', browser.lists)),
  ].filter(Boolean));
</script>

{[parts.slice(0, -1).join(', '), parts.at(-1)].filter(Boolean).join(t(' und '))}

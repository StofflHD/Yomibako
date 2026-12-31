<script>
  import { t } from './i18n.svelte.js';
  // Was dieser Browser ohne Anmeldung gemerkt hat, in Worten.
  let { browser } = $props();
  const parts = $derived([
    browser.books && (browser.books === 1 ? t('ein Buch') : t('{0} Bücher', browser.books)),
    browser.bookmarks && (browser.bookmarks === 1 ? t('ein Lesezeichen') : t('{0} Lesezeichen', browser.bookmarks)),
  ].filter(Boolean));
</script>

{parts.join(t(' und '))}

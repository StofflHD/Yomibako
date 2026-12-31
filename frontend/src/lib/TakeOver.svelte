<script>
  // Was dieser Browser ohne Anmeldung gemerkt hat, in Worten.
  let { browser } = $props();
  const parts = $derived([
    browser.books && (browser.books === 1 ? 'ein Buch' : `${browser.books} Bücher`),
    browser.bookmarks && (browser.bookmarks === 1 ? 'ein Lesezeichen' : `${browser.bookmarks} Lesezeichen`),
  ].filter(Boolean));
</script>

{parts.join(' und ')}

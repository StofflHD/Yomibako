import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [svelte()],
  // Das fertige Frontend liegt im Python-Paket, damit der Server ohne Node auskommt.
  build: {
    outDir: '../yomibako/static',
    emptyOutDir: true,
    // Schriften als data: verbietet die Content-Security-Policy.
    assetsInlineLimit: (file) => (file.endsWith('.woff2') ? false : undefined),
  },
  server: { proxy: { '/api': 'http://localhost:8080' } },
});

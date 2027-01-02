<script>
  import { t } from './i18n.svelte.js';
  import { coverUrl } from './api.js';
  let { href, src = null, id, version, title, subtitle = '', progress = null, done = false, fresh = '', available = true } = $props();
  let failed = $state(false);
</script>

<!-- Lange Namen sind auf zwei Zeilen gekürzt; die Maus zeigt sie ganz. -->
<a {href} {title} class={{ away: !available }}>
  <div class="image">
    {#if failed}
      <span class="fallback">{title}</span>
    {:else}
      <img src={src ?? coverUrl(id, version)} alt="" loading="lazy" onerror={() => (failed = true)} />
    {/if}
    {#if !available}<span class="tag">{t('Nicht erreichbar')}</span>{:else if fresh}<span class="tag fresh">{fresh}</span>{:else if done}<span class="tag">{t('Gelesen')}</span>{/if}
    {#if progress !== null}<span class="bar"><span style:width="{progress * 100}%"></span></span>{/if}
  </div>
  <strong>{title}</strong>
  {#if subtitle}<span class="muted">{subtitle}</span>{/if}
</a>

<style>
  a { display: block; text-decoration: none; min-width: 0; }
  .image { position: relative; aspect-ratio: 2 / 3; overflow: hidden; border-radius: 4px; background: var(--line); margin-bottom: 8px; }
  img { width: 100%; height: 100%; object-fit: cover; }
  a:hover .image { outline: 3px solid var(--accent); }
  .fallback { display: grid; place-items: center; height: 100%; padding: 12px; text-align: center; overflow-wrap: anywhere; color: var(--muted); }
  .away img { opacity: 0.4; }
  .tag { position: absolute; top: 8px; left: 8px; padding: 2px 8px; border-radius: 4px; background: #17191b; color: #fff; font-size: 0.75rem; font-weight: 600; }
  .fresh { background: var(--accent); color: var(--on-accent); }
  .bar { position: absolute; inset: auto 0 0; height: 5px; background: #17191bb0; }
  .bar span { display: block; height: 100%; background: var(--accent); }
  strong, .muted { display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; line-height: 1.3; overflow-wrap: anywhere; hyphens: auto; }
  strong { font-weight: 650; font-size: 0.95rem; }
  .muted { margin-top: 2px; }
</style>

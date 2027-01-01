<script>
  import { choice, NAMES } from './comics.svelte.js';
  import { t } from './i18n.svelte.js';
  let { sources, disabled = false, onchange = () => {} } = $props();
</script>

<div class="row">
  {#if sources.length > 1}
    <label>{t('Quelle')}
      <select bind:value={choice.source} {onchange} {disabled}>
        {#each sources as source (source)}<option value={source}>{NAMES[source]}</option>{/each}
      </select>
    </label>
  {/if}
  {#if choice.source === 'gcd'}
    <label>{t('Sprache der Ausgabe')}
      <select bind:value={choice.language} {onchange} {disabled}>
        <option value="de">{t('Deutsch')}</option>
        <option value="en">{t('Englisch')}</option>
        <option value="">{t('Alle')}</option>
      </select>
    </label>
  {/if}
</div>

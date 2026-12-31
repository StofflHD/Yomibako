<script>
  // Dialog: eine Serie oder einen einzelnen Band auf eine Leseliste setzen.
  import { api } from './api.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let { series } = $props();

  let dialog = $state();
  let lists = $state([]);
  let what = $state('');
  let target = $state('');
  let name = $state('');
  let error = $state('');

  export async function open() {
    lists = await api.get('/lists');
    [what, name, error] = ['', '', ''];
    target = String(lists[0]?.id ?? '');
    dialog.showModal();
  }
  async function save(event) {
    event.preventDefault();
    error = '';
    try {
      const id = target || (await api.post('/lists', { name })).id;
      target = String(id); // falls der zweite Schritt scheitert
      if (!lists.some((list) => String(list.id) === target)) lists.push({ id, name });
      const { added } = await api.post(`/lists/${id}/books`, what ? { book_id: Number(what) } : { series_id: series.id });
      const list = lists.find((item) => String(item.id) === target);
      toast(added ? t('Zu „{0}“ hinzugefügt.', list.name) : t('Steht schon in „{0}“.', list.name));
      dialog.close();
    } catch (e) {
      error = e.message;
    }
  }
</script>

<dialog bind:this={dialog} aria-labelledby="list-title">
  <form class="stack" onsubmit={save}>
    <h2 id="list-title">{t('Auf eine Leseliste setzen')}</h2>
    {#if series.books.length > 1}
      <label>{t('Was')}
        <select bind:value={what}>
          <option value="">{t('Ganze Serie')}</option>
          {#each series.books as book (book.id)}<option value={String(book.id)}>{book.title}</option>{/each}
        </select>
      </label>
    {/if}
    <label>{t('Leseliste')}
      <select bind:value={target}>
        {#each lists as list (list.id)}<option value={String(list.id)}>{list.name}</option>{/each}
        <option value="">{t('Neue Liste')}</option>
      </select>
    </label>
    {#if !target}<label>{t('Name der Liste')}<input bind:value={name} maxlength="100" required /></label>{/if}
    {#if error}<p class="error" role="alert">{error}</p>{/if}
    <div class="row end">
      <button type="button" onclick={() => dialog.close()}>{t('Abbrechen')}</button>
      <button class="primary">{t('Hinzufügen')}</button>
    </div>
  </form>
</dialog>

<style>
  dialog { width: min(420px, calc(100vw - 32px)); padding: 24px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); color: var(--ink); }
  dialog::backdrop { background: #000a; }
  .end { justify-content: flex-end; }
</style>

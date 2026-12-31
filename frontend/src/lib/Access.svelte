<script>
  import { t } from './i18n.svelte.js';
  import { api } from './api.js';
  import { toast } from './state.svelte.js';

  let { users } = $props();
  let data = $state(null);
  let folder = $state('');
  let error = $state('');
  const load = () => api.get('/admin/access').then((result) => (data = result));
  load();

  const readers = $derived(users.filter((user) => user.role !== 'admin'));
  const locked = $derived(new Set(data?.locks.map((lock) => lock.path)));
  const name = (path) => (path === '@lokal' ? t('Ganzer lokaler Ordner') : path.replace(/^@lokal\//, t('Lokal: ')));

  async function run(action) {
    error = '';
    try {
      await action();
    } catch (e) {
      error = e.message;
    }
    await load();
  }
  const requireLogin = (required) => run(async () => {
    await api.put('/admin/access', { login_required: required });
    toast(required ? t('Lesen geht jetzt nur noch mit Anmeldung.') : t('Lesen geht jetzt ohne Anmeldung.'));
  });
  function add(event) {
    event.preventDefault();
    run(async () => {
      await api.post('/admin/locks', { path: folder, users: [] });
      folder = '';
    });
  }
  const grant = (lock, user, on) => run(() =>
    api.put(`/admin/locks/${lock.id}`, { users: on ? [...lock.users, user.id] : lock.users.filter((id) => id !== user.id) }));
  function remove(lock) {
    if (!confirm(t('Schutz von „{0}“ aufheben? Danach sehen alle diesen Ordner.', name(lock.path)))) return;
    run(() => api.delete(`/admin/locks/${lock.id}`));
  }
</script>

{#if data}
  <section class="panel stack" aria-label={t('Zugriff')}>
    <h2>{t('Zugriff')}</h2>
    <label class="check">
      <input type="checkbox" checked={data.login_required} onchange={(e) => requireLogin(e.currentTarget.checked)} />
      {t('Lesen nur mit Anmeldung')}
    </label>
    <p class="muted">{t('Lesestände bleiben beim Umschalten erhalten. Was ein Browser ohne Anmeldung gemerkt hat, lässt sich beim Anmelden ins Konto übernehmen.')}</p>

    <h3>{t('Geschützte Ordner')}</h3>
    <p class="muted">{t('Diese Ordner samt Unterordnern sehen nur die ausgewählten Konten und alle Admins.')}</p>
    {#if data.locks.length}
      <ul class="list">
        {#each data.locks as lock (lock.id)}
          <li class="stack" aria-label={name(lock.path)}>
            <div class="row spread">
              <div>
                <strong>{name(lock.path)}</strong>
                {#if lock.count}<p class="muted">{lock.count === 1 ? t('Ein Buch') : t('{0} Bücher', lock.count)}</p>
                {:else}<p class="error">{t('Hier liegen gerade keine Bücher. Wurde der Ordner umbenannt oder verschoben, schütze ihn unter dem neuen Namen.')}</p>{/if}
              </div>
              <button class="quiet danger" onclick={() => remove(lock)}>{t('Schutz aufheben')}</button>
            </div>
            {#if readers.length}
              <div class="row">
                {#each readers as user (user.id)}
                  <label class="check"><input type="checkbox" checked={lock.users.includes(user.id)} onchange={(e) => grant(lock, user, e.currentTarget.checked)} />{user.username}</label>
                {/each}
              </div>
            {:else}<p class="muted">{t('Bisher sehen ihn nur Admins. Lege unten Konten an, um andere freizuschalten.')}</p>{/if}
          </li>
        {/each}
      </ul>
    {/if}
    <form class="row" onsubmit={add}>
      <select bind:value={folder} aria-label={t('Ordner schützen')} required>
        <option value="" disabled>{t('Ordner auswählen …')}</option>
        {#each data.folders.filter((path) => !locked.has(path)) as path (path)}<option value={path}>{name(path)}</option>{/each}
      </select>
      <button disabled={!folder}>{t('Schützen')}</button>
    </form>
    {#if error}<p class="error" role="alert">{error}</p>{/if}
  </section>
{/if}

<style>
  h3 { margin: 0; }
  strong { overflow-wrap: anywhere; }
  select { flex: 1; min-width: 0; }
  .check { display: flex; align-items: center; gap: 8px; }
  .check input { flex: none; width: 18px; height: 18px; min-height: 0; margin: 0; }
</style>

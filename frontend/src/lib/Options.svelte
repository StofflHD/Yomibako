<script>
  // Alles aus /etc/yomibako.env. Was hier geändert wird, geht der Datei vor.
  import { api } from './api.js';
  import { t } from './i18n.svelte.js';
  import { toast } from './state.svelte.js';
  let { proxy, onchange } = $props(); // proxy: Adresse, die noch nicht eingetragen ist

  const groups = $derived([
    [t('Ordner'), [
      ['media_dir', t('Medienordner'), t('Hier liegen die Mangas, falls oben unter „NAS“ der eingehängte Ordner gewählt ist. Yomibako liest hier nur.')],
      ['upload_dir', t('Ordner für Uploads'), t('Schon hochgeladene Bücher ziehen nicht mit um. Verschiebe sie vorher selbst.')],
      ['backup_copy_dir', t('Zweiter Ort für Sicherungen'), t('Am besten außerhalb des Containers, etwa ein eingebundener Ordner. Leer heißt keine Kopie.')],
      ['data_dir', t('Datenordner'), t('Datenbank, Cover und diese Einstellungen. Lässt sich nur in der .env ändern.')],
    ]],
    [t('Betrieb'), [
      ['scan_interval', t('Minuten zwischen zwei Scans'), t('0 heißt nur von Hand.'), { type: 'number', min: 0, max: 10080, step: 'any' }],
      ['cache_mb', t('Platz für entpackte CBR und CB7 in MB'), '', { type: 'number', min: 100, max: 1000000 }],
      ['session_days', t('Abmelden nach Tagen ohne Nutzung'), '', { type: 'number', min: 1, max: 3650 }],
    ]],
    [t('Netzwerk'), [
      ['trusted_proxies', t('Vertraute Proxys'), t('IP-Adressen mit Komma trennen. Trage nur deinen Reverse Proxy ein.')],
      ['host', t('Adresse, auf der Yomibako lauscht'), t('0.0.0.0 heißt auf allen.')],
      ['port', t('Port'), t('Ein Reverse Proxy muss den neuen Port auch kennen.'), { type: 'number', min: 1, max: 65535 }],
    ]],
  ]);

  let data = $state(null);
  let form = $state({});
  let busy = $state(false);
  let error = $state('');
  async function load() {
    data = await api.get('/admin/options');
    form = { ...data.values };
  }
  load();

  const changed = $derived(data ? Object.keys(data.env).filter((key) => form[key] !== data.values[key]) : []);

  async function save(event) {
    event?.preventDefault();
    const moved = changed.includes('port') || changed.includes('host');
    if (moved && !confirm(t('Yomibako ist danach nur noch über {0}, Port {1} erreichbar. Fortfahren?', form.host, form.port))) return;
    busy = true;
    error = '';
    try {
      const old = data;
      await api.patch('/admin/options', Object.fromEntries(changed.map((key) => [key, form[key]])));
      if (changed.includes('port') && Number(location.port || 80) === old.values.port) {
        // Ohne Proxy geöffnet: Die Seite zieht mit um.
        await new Promise((done) => setTimeout(done, 5000));
        const url = new URL(location.href);
        url.port = form.port;
        location.href = url;
        return;
      }
      await restarted(old.started);
      toast(t('Gespeichert. Yomibako ist neu gestartet.'));
      await load();
      onchange();
    } catch (e) {
      error = e.message;
    }
    busy = false;
  }
  async function restarted(before) {
    for (let n = 0; n < 60; n++) {
      await new Promise((done) => setTimeout(done, 500));
      const now = await api.get('/admin/options').catch(() => null);
      if (now?.started && now.started !== before) return;
    }
    throw new Error(t('Gespeichert, aber Yomibako antwortet nach dem Neustart noch nicht.'));
  }
  function addProxy() {
    form.trusted_proxies = [form.trusted_proxies, proxy].filter(Boolean).join(',');
    save();
  }
</script>

{#if data}
  <section class="panel stack" aria-label={t('Server-Einstellungen')}>
    <h2>{t('Server-Einstellungen')}</h2>
    {#if proxy}
      <div class="stack notice">
        <p>{t('Du greifst über den Proxy {0} zu, aber Yomibako vertraut ihm noch nicht.', proxy)}</p>
        <button onclick={addProxy} disabled={busy}>{t('Proxy eintragen')}</button>
      </div>
    {/if}
    <p class="muted">{t('Was du hier änderst, geht der Datei /etc/yomibako.env vor. Beim Speichern startet Yomibako kurz neu, laufende Uploads brechen ab.')}</p>
    <form class="stack" onsubmit={save}>
      {#each groups as [title, fields] (title)}
        <fieldset class="stack">
          <legend>{title}</legend>
          {#each fields as [key, label, hint, attributes] (key)}
            <div>
              <label>{label}
                {#if attributes}<input bind:value={form[key]} {...attributes} required />
                {:else}<input bind:value={form[key]} disabled={key === 'data_dir'} required={['media_dir', 'upload_dir', 'host'].includes(key)} autocapitalize="none" autocomplete="off" spellcheck="false" />{/if}
              </label>
              {#if hint}<p class="muted">{hint}</p>{/if}
              {#if key in data.env && form[key] !== data.env[key]}
                <p class="muted">{t('In der .env:')} <code>{data.env[key] === '' ? t('leer') : data.env[key]}</code>
                  <button type="button" class="link" onclick={() => (form[key] = data.env[key])} aria-label={t('{0} auf den Wert der .env setzen', label)}>{t('Übernehmen')}</button></p>
              {/if}
            </div>
          {/each}
        </fieldset>
      {/each}
      {#if error}<p class="error" role="alert">{error}</p>{/if}
      <div class="row"><button class="primary" disabled={busy || !changed.length}>{busy ? t('Startet neu …') : t('Speichern und neu starten')}</button></div>
    </form>
  </section>
{/if}

<style>
  fieldset { border: 0; margin: 0; padding: 0; gap: 14px; min-width: 0; }
  legend { font-weight: 650; padding: 0; margin-bottom: 10px; }
  input { width: 100%; }
  input[type='number'] { max-width: 180px; }
  input:disabled { opacity: 0.6; }
  label + p { margin-top: 4px; }
  code { overflow-wrap: anywhere; }
  .link { min-height: 0; padding: 0; border: 0; background: none; text-decoration: underline; font-weight: 400; margin-left: 6px; }
  .notice { gap: 10px; justify-items: start; }
</style>

import { t, tr } from './i18n.svelte.js';

// Liegt außerhalb der Seite, damit Uploads beim Wechsel der Ansicht weiterlaufen.
export const uploads = $state({ queue: [], finished: 0 });

let running = false;

/** items: [{ name, images?, files: [{ file, name, folder }] }], je Eintrag ein Buch */
export function addUploads(items) {
  uploads.queue = uploads.queue.filter((u) => u.status !== 'done');
  // files bleibt außerhalb des Zustands, sonst würde jede Datei einzeln überwacht.
  for (const { name, images = 0, files } of items) {
    uploads.queue.push({ name, images, take: () => files, status: 'waiting', progress: 0, error: '' });
  }
  run();
}

// Nacheinander: schont den Container und hält die Reihenfolge ein.
async function run() {
  if (running) return;
  running = true;
  let next;
  while ((next = uploads.queue.find((u) => u.status === 'waiting'))) {
    next.status = 'sending';
    next.error = await send(next);
    next.status = next.error ? 'failed' : 'done';
    next.take = null;
    uploads.finished += 1;
  }
  running = false;
}

async function send(item) {
  const files = item.take();
  const total = files.reduce((sum, f) => sum + f.file.size, 0) || 1;
  let done = 0;
  for (const [n, file] of files.entries()) {
    const error = await sendFile(file, n === files.length - 1, (bytes) => (item.progress = Math.min(1, (done + bytes) / total)));
    if (error) return files.length > 1 ? `${file.name}: ${error}` : error;
    done += file.file.size;
  }
  return '';
}

function sendFile({ file, name, folder }, scan, onProgress) {
  return new Promise((resolve) => {
    // fetch kann keinen Upload-Fortschritt melden.
    const request = new XMLHttpRequest();
    const query = new URLSearchParams({ name, folder, scan });
    request.open('POST', `/api/admin/uploads?${query}`);
    request.setRequestHeader('X-Yomibako', '1');
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.upload.onprogress = (event) => onProgress(event.loaded);
    request.onerror = () => resolve(t('Die Verbindung wurde unterbrochen.'));
    request.onload = () => {
      if (request.status === 201) return resolve('');
      if (request.status === 413) return resolve(t('Der Reverse Proxy lässt so große Dateien nicht durch.'));
      try {
        const { detail } = JSON.parse(request.responseText);
        resolve(typeof detail === 'string' ? tr(detail) : t('Das hat nicht geklappt.'));
      } catch {
        resolve(t('Das hat nicht geklappt.'));
      }
    };
    request.send(file);
  });
}

window.addEventListener('beforeunload', (event) => {
  if (running) event.preventDefault();
});

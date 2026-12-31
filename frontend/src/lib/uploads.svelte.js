// Liegt außerhalb der Seite, damit Uploads beim Wechsel der Ansicht weiterlaufen.
export const uploads = $state({ queue: [], finished: 0 });

let running = false;

export function addFiles(files, series) {
  uploads.queue = uploads.queue.filter((u) => u.status !== 'done');
  for (const file of files) {
    uploads.queue.push({ file, name: file.name, series, status: 'waiting', progress: 0, error: '' });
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
    next.file = null;
    uploads.finished += 1;
  }
  running = false;
}

function send(item) {
  return new Promise((resolve) => {
    // fetch kann keinen Upload-Fortschritt melden.
    const request = new XMLHttpRequest();
    const query = new URLSearchParams({ name: item.name, series: item.series });
    request.open('POST', `/api/admin/uploads?${query}`);
    request.setRequestHeader('X-Yomibako', '1');
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.upload.onprogress = (event) => (item.progress = event.loaded / event.total);
    request.onerror = () => resolve('Die Verbindung wurde unterbrochen.');
    request.onload = () => {
      if (request.status === 201) return resolve('');
      if (request.status === 413) return resolve('Der Reverse Proxy lässt so große Dateien nicht durch.');
      try {
        const { detail } = JSON.parse(request.responseText);
        resolve(typeof detail === 'string' ? detail : 'Das hat nicht geklappt.');
      } catch {
        resolve('Das hat nicht geklappt.');
      }
    };
    request.send(item.file);
  });
}

window.addEventListener('beforeunload', (event) => {
  if (running) event.preventDefault();
});

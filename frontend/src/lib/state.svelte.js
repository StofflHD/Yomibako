export const app = $state({ user: null, offline: false, install: null, toast: '', route: parse() });

/** Wem ein auf dem Gerät gemerkter Lesestand gehört. */
export const owner = () => (app.user.role === 'guest' ? 'guest' : app.user.id);

/** Ob sich dieser Browser ohne Anmeldung etwas gemerkt hat, das sich übernehmen lässt. */
export const hasMemory = () => Object.values(app.user.browser).some(Boolean);

function parse() {
  const [path, query = ''] = location.hash.slice(1).split('?');
  const [page = '', id = ''] = path.split('/').filter(Boolean);
  return { page, id: Number(id), query: new URLSearchParams(query) };
}

window.addEventListener('hashchange', () => (app.route = parse()));

// Der Browser bietet das Installieren an; den Knopf dazu zeigen die Einstellungen.
window.addEventListener('beforeinstallprompt', (event) => {
  event.preventDefault();
  app.install = event;
});
window.addEventListener('appinstalled', () => (app.install = null));

let timer;
export function toast(message) {
  app.toast = message;
  clearTimeout(timer);
  timer = setTimeout(() => (app.toast = ''), 4000);
}

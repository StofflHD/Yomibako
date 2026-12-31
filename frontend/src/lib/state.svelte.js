export const app = $state({ user: null, toast: '', route: parse() });

function parse() {
  const [path, query = ''] = location.hash.slice(1).split('?');
  const [page = '', id = ''] = path.split('/').filter(Boolean);
  return { page, id: Number(id), query: new URLSearchParams(query) };
}

window.addEventListener('hashchange', () => (app.route = parse()));

let timer;
export function toast(message) {
  app.toast = message;
  clearTimeout(timer);
  timer = setTimeout(() => (app.toast = ''), 4000);
}

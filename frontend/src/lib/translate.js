// Deutsch steht im Code, Englisch in en.json (Oberfläche) und en-server.json
// (Meldungen des Servers). {0}, {1} … sind Platzhalter.
import en from './en.json' with { type: 'json' };
import server from './en-server.json' with { type: 'json' };

export function translate(language, text, values = []) {
  const found = language === 'en' ? (en[text] ?? text) : text;
  return found.replace(/\{(\d)\}/g, (_, n) => values[n] ?? '');
}

const patterns = Object.keys(server)
  .filter((key) => key.includes('{0}'))
  .map((key) => [new RegExp(`^${key.replace(/[.*+?^$()[\]\\|]/g, '\\$&').replace('{0}', '(.*)')}$`, 's'), server[key]]);

/** Übersetzt eine fertige Meldung vom Server; Unbekanntes bleibt, wie es ist. */
export function translateMessage(language, text) {
  if (language !== 'en' || !text) return text;
  if (Object.hasOwn(server, text)) return server[text];
  if (text.includes('\n')) return text.split('\n').map((line) => translateMessage(language, line)).join('\n');
  for (const [pattern, english] of patterns) {
    const match = text.match(pattern);
    if (match) return english.replace('{0}', () => translateMessage(language, match[1]));
  }
  return text;
}

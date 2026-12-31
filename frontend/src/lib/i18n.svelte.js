// Die Sprache gilt wie die Darstellung für diesen Browser.
import { translate, translateMessage } from './translate.js';

const KEY = 'yomibako-language';
const own = navigator.languages?.[0] ?? navigator.language ?? 'de';
const resolve = (choice) => (choice === 'auto' ? (/^de\b/i.test(own) ? 'de' : 'en') : choice);

export function getLanguage() {
  const choice = localStorage.getItem(KEY);
  return choice === 'de' || choice === 'en' ? choice : 'auto';
}

let current = $state(resolve(getLanguage()));
document.documentElement.lang = current;

export function setLanguage(choice) {
  localStorage.setItem(KEY, choice);
  current = resolve(choice);
  document.documentElement.lang = current;
}

export const language = () => current;

/** Text der Oberfläche */
export const t = (text, ...values) => translate(current, text, values);
/** Meldung, Genre oder Status vom Server */
export const tr = (text) => translateMessage(current, text);
/** Für Datum und Zahlen */
export const locale = () => (current === 'de' ? 'de-DE' : /^en\b/i.test(own) ? own : 'en-GB');

// Felder aus ComicInfo.xml in der Reihenfolge, in der sie im Editor stehen
import { t } from './i18n.svelte.js';

export const mainFields = () => [
  ['series', t('Serie')],
  ['title', t('Titel')],
  ['number', t('Nummer')],
  ['volume', t('Band (bei US-Comics das Startjahr)')],
  ['count', t('Anzahl der Bände oder Hefte')],
  ['year', t('Jahr')],
  ['month', t('Monat')],
  ['day', t('Tag')],
  ['writer', t('Autor')],
  ['penciller', t('Zeichner')],
  ['publisher', t('Verlag')],
  ['genre', t('Genre')],
];
export const moreFields = () => [
  ['inker', t('Tusche')],
  ['colorist', t('Farben')],
  ['letterer', t('Lettering')],
  ['cover_artist', t('Coverzeichner')],
  ['editor', t('Redaktion')],
  ['translator', t('Übersetzer')],
  ['imprint', t('Imprint')],
  ['format', t('Format')],
  ['language', t('Sprache (Kürzel, etwa de)')],
  ['age_rating', t('Altersfreigabe')],
  ['story_arc', t('Handlungsbogen')],
  ['characters', t('Figuren')],
  ['teams', t('Gruppen')],
  ['locations', t('Orte')],
  ['tags', t('Schlagwörter')],
  ['web', t('Webseite')],
];
export const NUMERIC = new Set(['volume', 'count', 'year', 'month', 'day']);

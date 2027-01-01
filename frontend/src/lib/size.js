import { locale } from './i18n.svelte.js';

export const size = (bytes) =>
  bytes >= 1e9
    ? `${(bytes / 1e9).toLocaleString(locale(), { maximumFractionDigits: 1 })} GB`
    : bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.ceil(bytes / 1e3)} KB`;

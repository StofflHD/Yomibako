const KEY = 'yomibako-theme';

export const getTheme = () => localStorage.getItem(KEY) ?? 'auto';

export function applyTheme(theme = getTheme()) {
  localStorage.setItem(KEY, theme);
  if (theme === 'auto') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

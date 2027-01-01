// Helligkeit, Farbton und Bildgröße gelten für dieses Gerät, nicht für Konto oder Serie.
const KEY = 'yomibako-display';
export const NORMAL = { brightness: 100, sepia: false, small: false };

export function loadDisplay() {
  try {
    const { brightness, sepia, small } = JSON.parse(localStorage.getItem(KEY)) ?? {};
    return { brightness: brightness >= 30 && brightness <= 100 ? brightness : 100, sepia: sepia === true, small: small === true };
  } catch {
    return { ...NORMAL };
  }
}

export const saveDisplay = (display) => localStorage.setItem(KEY, JSON.stringify(display));

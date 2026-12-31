import { expect, test } from '@playwright/test';

async function login(page, target = '/#/files') {
  await page.goto(target);
  await page.getByLabel('Benutzername').fill('chef');
  await page.getByLabel('Passwort').fill('geheim-123');
  await page.locator('form').getByRole('button', { name: 'Anmelden' }).click();
}
const row = (page, name) => page.locator('li.entry', { hasText: name });

test('Der Admin-Bereich verlangt eine Anmeldung', async ({ page }) => {
  await page.goto('/#/');
  await expect(page.getByRole('link', { name: 'Verwaltung' })).toHaveCount(0);
  for (const path of ['admin', 'files']) {
    await page.goto(`/#/${path}`);
    await expect(page.getByRole('heading', { name: 'Anmelden' })).toBeVisible();
  }
  await page.getByLabel('Benutzername').fill('chef');
  await page.getByLabel('Passwort').fill('falsch');
  await page.locator('form').getByRole('button', { name: 'Anmelden' }).click();
  await expect(page.getByRole('alert')).toHaveText('Benutzername oder Passwort ist falsch.');

  await login(page, '/#/login');
  await expect(page.getByRole('heading', { name: 'Verwaltung' })).toBeVisible();
  await page.getByRole('link', { name: 'Konto' }).click();
  await page.getByRole('button', { name: 'Abmelden' }).click();
  await expect(page.getByRole('link', { name: 'Anmelden' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Verwaltung' })).toHaveCount(0);
});

test('Abgelaufene Anmeldung führt zurück zum Formular', async ({ page, context }) => {
  await login(page);
  await expect(row(page, 'Solo.cbz')).toBeVisible();
  await context.clearCookies();
  await page.getByRole('link', { name: 'Verwaltung' }).click();
  await expect(page.getByRole('heading', { name: 'Anmelden' })).toBeVisible();
});

test('Dateien verwalten', async ({ page }) => {
  await login(page);
  await page.getByRole('button', { name: 'Neuer Ordner' }).click();
  await page.getByLabel('Name').fill('Ziel');
  await page.keyboard.press('Enter');
  await expect(row(page, 'Ziel')).toBeVisible();

  await row(page, 'Solo.cbz').dragTo(row(page, 'Ziel'));
  await expect(row(page, 'Solo.cbz')).toHaveCount(0);
  await row(page, 'Ziel').getByRole('link').click();
  await expect(row(page, 'Solo.cbz')).toBeVisible();

  await page.getByLabel('Solo.cbz auswählen').check();
  await page.getByRole('button', { name: 'Umbenennen' }).click();
  await page.keyboard.type('Neu');
  await page.keyboard.press('Enter');
  await expect(row(page, 'Neu.cbz')).toBeVisible();

  await page.locator('input[type=file]').setInputFiles({ name: 'kaputt.cbz', mimeType: '', buffer: Buffer.from('nix') });
  await expect(page.getByText('Die Datei ist beschädigt oder kein CBZ/CBR-Archiv.')).toBeVisible();

  await page.getByLabel('Alle auswählen').check();
  await page.getByRole('button', { name: 'Löschen' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Löschen' }).click();
  await expect(page.getByText('Dieser Ordner ist leer')).toBeVisible();

  // Das gelöschte Buch lässt sich in der Verwaltung endgültig entfernen.
  await page.getByRole('link', { name: 'Verwaltung' }).click();
  await page.getByText('Ein verschwundenes Buch').click();
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Einträge entfernen' }).click();
  await expect(page.getByText('verschwundenes Buch')).toHaveCount(0);
});

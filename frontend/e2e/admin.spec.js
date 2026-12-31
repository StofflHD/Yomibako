import fs from 'node:fs';
import path from 'node:path';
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
  await page.getByRole('button', { name: 'Abmelden' }).first().click();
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

  await page.getByLabel('Dateien zum Hochladen').setInputFiles({ name: 'kaputt.cbz', mimeType: '', buffer: Buffer.from('nix') });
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

test('Ganze Ordner hochladen', async ({ page }, info) => {
  // 1×1-Bilder; der Scanner braucht nur die Namen.
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
  const root = info.outputPath('Sammlung');
  for (const file of ['Serie A/Kapitel 1/1.png', 'Serie A/Kapitel 1/2.png', 'Serie A/Kapitel 2/1.png', 'notiz.txt']) {
    fs.mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    fs.writeFileSync(path.join(root, file), png);
  }
  await login(page);
  const picker = page.getByLabel('Ordner zum Hochladen');
  await picker.setInputFiles(root);
  await expect(page.getByText('2 von 2 hochgeladen')).toBeVisible();
  await expect(page.getByText('Eine andere Datei übersprungen.')).toBeVisible();
  await row(page, 'Sammlung').getByRole('link').click();
  await row(page, 'Serie A').getByRole('link').click();
  await expect(row(page, 'Kapitel 1')).toContainText('2 Seiten');

  // Noch einmal mit einer neuen Seite: Nur sie wird übertragen.
  fs.writeFileSync(path.join(root, 'Serie A/Kapitel 2/2.png'), png);
  await page.goto('/#/files');
  let sent = 0;
  page.on('request', (request) => (sent += request.url().includes('/uploads?')));
  await picker.setInputFiles(root);
  await expect(page.getByText('Ein Buch gibt es hier schon.')).toBeVisible();
  await expect(page.getByText('Fertig')).toBeVisible();
  expect(sent).toBe(1);
  await page.goto('/#/files?path=Sammlung/Serie A');
  await expect(row(page, 'Kapitel 2')).toContainText('2 Seiten');
});

test('Ordner hineinziehen', async ({ page }) => {
  await login(page);
  await expect(page.getByRole('group', { name: 'Inhalt des Ordners' })).toBeVisible();
  // Echte Ordner lassen sich im Testbrowser nicht ziehen, daher nachgebaute Einträge.
  await page.evaluate(() => {
    const file = (name) => ({ name, isDirectory: false, file: (resolve) => resolve(new File([name], name)) });
    const folder = (name, children) => ({
      name,
      isDirectory: true,
      createReader: () => ({ readEntries: (resolve) => resolve(children.splice(0, 100)) }),
    });
    const pages = Array.from({ length: 120 }, (_, n) => file(`${n + 1}.jpg`));
    const entry = folder('Gezogen', [folder('Kapitel 1', pages)]);
    const items = [{ kind: 'file', webkitGetAsEntry: () => entry, getAsFile: () => null }];
    const event = new Event('drop', { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'dataTransfer', { value: { items, types: ['Files'] } });
    document.querySelector('.files').dispatchEvent(event);
  });
  await expect(page.getByText('Gezogen/Kapitel 1 (120 Bilder)')).toBeVisible();
  await expect(page.getByText('Fertig')).toBeVisible();
  await row(page, 'Gezogen').getByRole('link').click();
  await expect(row(page, 'Kapitel 1')).toContainText('120 Seiten');
});

test('Sichern und wiederherstellen', async ({ page }) => {
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'Sicherung' });
  await panel.getByRole('button', { name: 'Jetzt sichern' }).click();
  await expect(panel.getByText('Von Hand')).toBeVisible();
  const download = page.waitForEvent('download');
  await panel.getByRole('link', { name: /herunterladen/ }).first().click();
  const file = await (await download).path();

  await page.getByLabel('Benutzername').fill('spaeter');
  await page.getByLabel(/^Passwort/).fill('langgenug');
  await page.getByRole('button', { name: 'Benutzer anlegen' }).click();
  await expect(page.locator('li strong', { hasText: 'spaeter' })).toBeVisible();

  page.on('dialog', (dialog) => dialog.accept());
  await panel.getByLabel('Sicherungsdatei').setInputFiles({ name: 'x.db.gz', mimeType: '', buffer: Buffer.from('nix') });
  await expect(panel.getByRole('alert')).toHaveText('Das ist keine Sicherung von Yomibako.');
  await panel.getByLabel('Sicherungsdatei').setInputFiles(file);
  await expect(page.getByRole('heading', { name: 'Anmelden' })).toBeVisible();
  await login(page, '/#/admin');
  await expect(panel.getByText('Vor einer Wiederherstellung')).toBeVisible();
  await expect(page.locator('li strong', { hasText: 'spaeter' })).toHaveCount(0);
});

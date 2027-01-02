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
  await expect(page.getByRole('navigation').getByRole('link', { name: 'Anmelden' })).toBeVisible();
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
  await expect(page.getByText('Die Datei ist beschädigt oder kein CBZ, CBR, CB7 oder PDF.')).toBeVisible();

  await page.getByLabel('Alle auswählen').check();
  await page.getByRole('button', { name: 'Löschen' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Löschen' }).click();
  await expect(page.getByText('Dieser Ordner ist leer')).toBeVisible();

  // Aus dem Papierkorb zurückholen und dann wirklich löschen
  await page.getByRole('link', { name: 'Papierkorb (1)' }).click();
  const bin = page.getByRole('group', { name: 'Inhalt des Papierkorbs' });
  await expect(bin.getByText('aus Ziel')).toBeVisible();
  await bin.getByLabel('Neu.cbz').check();
  await page.getByRole('button', { name: 'Wiederherstellen' }).click();
  await expect(page.getByText('Der Papierkorb ist leer.')).toBeVisible();
  await page.goto('/#/files?path=Ziel');
  await page.getByLabel('Neu.cbz auswählen').check();
  await page.getByRole('button', { name: 'Löschen' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Löschen' }).click();
  await page.getByRole('link', { name: 'Papierkorb (1)' }).click();
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Papierkorb leeren' }).click();
  await expect(page.getByText('Der Papierkorb ist leer.')).toBeVisible();

  // Erst jetzt gilt das Buch als verschwunden und lässt sich endgültig entfernen.
  await page.getByRole('link', { name: 'Verwaltung' }).click();
  const cleanup = page.getByRole('region', { name: 'Bereinigen' });
  await expect(cleanup.getByText('Datei nicht mehr da')).toBeVisible();
  page.once('dialog', (dialog) => dialog.accept());
  await cleanup.getByRole('button', { name: 'Auswahl entfernen (1)' }).click();
  await expect(cleanup.getByText('Alle Bücher sind verfügbar.')).toBeVisible();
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
  await page.getByRole('dialog').getByRole('button', { name: 'Hochladen' }).click();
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
  await page.getByRole('dialog').getByRole('button', { name: 'Hochladen' }).click();
  await expect(page.getByText('Ein Buch gibt es hier schon.')).toBeVisible();
  await expect(page.getByText('Fertig')).toBeVisible();
  expect(sent).toBe(1);
  await page.goto('/#/files?path=Sammlung/Serie A');
  await expect(row(page, 'Kapitel 2')).toContainText('2 Seiten');
});

test('Mehrere Ordner zusammen hochladen', async ({ page }, info) => {
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
  const make = (...files) => files.forEach((file) => {
    fs.mkdirSync(path.dirname(info.outputPath(file)), { recursive: true });
    fs.writeFileSync(info.outputPath(file), png);
  });
  make('Downloads/Mond/Kapitel 1/1.png', 'Downloads/Sonne/Kapitel 1/1.png', 'Downloads/Urlaub/Strand/1.png', 'Stern/Kapitel 1/1.png', 'Stern/Kapitel 2/1.png', 'Texte/a.txt');
  await login(page);
  const picker = page.getByLabel('Ordner zum Hochladen');
  const dialog = page.getByRole('dialog', { name: 'Ordner hochladen' });
  await picker.setInputFiles(info.outputPath('Downloads'));
  await dialog.getByRole('checkbox', { name: 'Urlaub' }).uncheck();
  await dialog.getByLabel('Ordner „Downloads“ selbst mit anlegen').uncheck();
  await picker.setInputFiles(info.outputPath('Stern'));
  await picker.setInputFiles(info.outputPath('Stern')); // doppelt gewählt, einmal aufgeführt
  await expect(dialog.getByRole('region')).toHaveCount(2);
  await picker.setInputFiles(info.outputPath('Texte'));
  await expect(dialog.getByRole('alert')).toContainText('nichts zum Hochladen');
  await dialog.getByRole('button', { name: 'Stern umbenennen' }).click();
  const name = dialog.getByLabel('Neuer Name für Stern');
  await name.fill('a/b');
  await name.press('Enter');
  await expect(name).toBeVisible(); // nicht erlaubt, bleibt offen
  await name.fill('Komet');
  await name.press('Enter');
  await dialog.getByRole('button', { name: 'Mond umbenennen' }).click();
  await dialog.getByLabel('Neuer Name für Mond').fill('Sonne');
  await dialog.getByRole('button', { name: 'Hochladen (4 Bücher)' }).click();
  await expect(dialog.getByRole('alert')).toContainText('zweimal');
  await dialog.getByRole('button', { name: 'Sonne umbenennen' }).first().click();
  await dialog.getByLabel('Neuer Name für Mond').fill('Vollmond');
  await dialog.getByRole('button', { name: 'Hochladen (4 Bücher)' }).click();
  await expect(page.getByText('4 von 4 hochgeladen')).toBeVisible();
  for (const name of ['Vollmond', 'Sonne', 'Komet']) await expect(row(page, name)).toBeVisible();
  for (const name of ['Downloads', 'Urlaub', 'Mond', 'Stern']) await expect(page.getByLabel(`${name} auswählen`, { exact: true })).toHaveCount(0);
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
  await expect(panel.getByText('Vor Wiederherstellen oder Bereinigen').first()).toBeVisible();
  await expect(page.locator('li strong', { hasText: 'spaeter' })).toHaveCount(0);
});

test('Zugriff einschränken und Lesestand übernehmen', async ({ page, browser, baseURL }) => {
  const other = await browser.newContext({ baseURL });
  const visitor = await other.newPage();
  await visitor.goto('/#/library');
  await visitor.getByRole('link', { name: 'Glasstadt' }).click();
  await visitor.locator('a.book', { hasText: 'Band 1' }).click();
  await expect(visitor.getByAltText('Seite 1', { exact: true })).toBeVisible();
  const saved = visitor.waitForResponse((r) => r.url().endsWith('/progress') && r.ok());
  await visitor.keyboard.press('ArrowLeft');
  await visitor.keyboard.press('b');
  await expect(visitor.getByText('Seite 2 gemerkt')).toBeVisible();
  await saved;

  await login(page, '/#/admin');
  await expect(page.getByRole('heading', { name: 'Verwaltung' })).toBeVisible();
  const reader = `leser${Date.now()}`;
  await page.getByLabel('Benutzername').fill(reader);
  await page.getByLabel(/^Passwort/).fill('geheim-456');
  await page.getByRole('button', { name: 'Benutzer anlegen' }).click();
  const panel = page.getByRole('region', { name: 'Zugriff' });
  await panel.getByLabel('Ordner schützen').selectOption('Glasstadt');
  await panel.getByRole('button', { name: 'Schützen', exact: true }).click();
  const lock = panel.getByRole('listitem', { name: 'Glasstadt' });
  await expect(lock.getByText(/Bücher/)).toBeVisible();
  await visitor.goto('/#/library');
  await expect(visitor.getByRole('link', { name: 'Bergwacht' })).toBeVisible();
  await expect(visitor.getByRole('link', { name: 'Glasstadt' })).toHaveCount(0);

  await lock.getByLabel(reader).check();
  await panel.getByLabel('Lesen nur mit Anmeldung').check();
  await expect(page.getByText('nur noch mit Anmeldung.')).toBeVisible();

  // Auch in einer offenen Seite erscheint jetzt die Anmeldung.
  await visitor.getByRole('link', { name: 'Start' }).click();
  await expect(visitor.getByRole('heading', { name: 'Anmelden' })).toBeVisible();
  await expect(visitor.getByRole('navigation').getByRole('link')).toHaveCount(0);
  await visitor.getByLabel('Benutzername').fill(reader);
  await visitor.getByLabel('Passwort').fill('geheim-456');
  await visitor.getByLabel(/ein Buch und ein Lesezeichen/).check();

  await visitor.locator('form').getByRole('button', { name: 'Anmelden' }).click();
  await visitor.getByRole('link', { name: 'Lesezeichen' }).click();
  await expect(visitor.getByText('Glasstadt').first()).toBeVisible();

  // Aufräumen, denn die anderen Tests lesen ohne Anmeldung.
  await panel.getByLabel('Lesen nur mit Anmeldung').uncheck();
  page.once('dialog', (dialog) => dialog.accept());
  await lock.getByRole('button', { name: 'Schutz aufheben' }).click();
  await expect(lock).toHaveCount(0);
  await other.close();
});

test('Metadaten von AniList übernehmen', async ({ page, context }) => {
  // Statt des echten Sprachmodells, das 25 MB groß ist
  await context.route(/translator\.worker/, (route) => route.fulfill({
    contentType: 'text/javascript',
    body: 'onmessage = ({ data }) => postMessage({ id: data.id, texts: data.texts.map((text) => "Deutsch: " + text) })',
  }));
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'Metadaten' });
  await panel.getByLabel('AniList verwenden').check();
  await panel.getByRole('link', { name: /Serien zuordnen/ }).click();
  await expect(page.getByRole('heading', { name: 'Bergwacht' })).toBeVisible();
  await page.getByRole('button', { name: 'Keiner passt' }).click();
  await expect(page.getByRole('heading', { name: 'Bergwacht' })).toHaveCount(0);
  // Dazwischen können Serien aus anderen Tests stehen.
  while (!(await page.getByRole('heading', { name: 'Glasstadt' }).isVisible())) await page.getByRole('button', { name: 'Später' }).click();
  await page.getByRole('button', { name: 'Bei AniList suchen' }).click();
  await expect.poll(() => page.locator('li img').first().evaluate((img) => img.naturalWidth)).toBe(200);
  await page.getByRole('button', { name: 'Glasstadt übernehmen', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Glasstadt' })).toHaveCount(0);

  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Glasstadt' }).click();
  await expect(page.getByText('Deutsch: Kursiv & mehr.')).toBeVisible();
  await page.getByRole('button', { name: 'Original anzeigen' }).click();
  await expect(page.getByText('Deutsch: Kursiv & mehr.')).toHaveCount(0);
  await expect(page.getByText('Kursiv & mehr.')).toBeVisible();
  await expect(page.getByText('Komödie, Drama, Abgeschlossen, insgesamt 7 Bände')).toBeVisible();
  await expect(page.locator('img.cover')).toHaveAttribute('src', /series/);
  // Für alle Serien auf das Cover aus dem Buch umstellen und zurück
  for (const [source, url] of [['Aus dem Buch', /books/], ['Von AniList', /series/]]) {
    await page.goto('/#/admin');
    await panel.getByLabel(source).check();
    await expect(page.getByText('Gespeichert.')).toBeVisible();
    await expect(panel.getByLabel(source)).toBeChecked();
    await page.goto('/#/library');
    await page.getByRole('link', { name: 'Glasstadt' }).click();
    await expect(page.locator('img.cover')).toHaveAttribute('src', url);
  }
  // Die Übersetzung von Hand verbessern
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await expect(page.getByLabel('Beschreibung')).toHaveValue(/^Deutsch: Erste Zeile/);
  await page.getByLabel('Beschreibung').fill('Von Hand geschrieben.');
  await page.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByText('Von Hand geschrieben.')).toBeVisible();
  await expect(page.getByText('Automatisch übersetzt.')).toHaveCount(0);
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByLabel('Beschreibung').fill('');
  await page.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByText('Deutsch: Kursiv & mehr.')).toBeVisible();
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByRole('button', { name: 'AniList-Daten entfernen' }).click();
  await expect(page.getByText('Kursiv & mehr.')).toHaveCount(0);
  await page.goto('/#/admin');
  await panel.getByLabel('AniList verwenden').uncheck();
});

test('Deutschen Comic über die Grand Comics Database zuordnen', async ({ page }) => {
  page.on('dialog', (dialog) => dialog.accept());
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'Comicdaten' });
  await panel.getByLabel('Grand Comics Database verwenden').check();
  await panel.getByText('Konto eintragen für mehr Abfragen').click();
  await panel.getByLabel('Benutzername bei der Grand Comics Database').fill('ich');
  await panel.getByLabel('Passwort bei der Grand Comics Database').fill('falsch');
  await panel.getByRole('button', { name: 'Konto verbinden' }).click();
  await expect(panel.getByRole('alert')).toHaveText('Benutzername oder Passwort ist falsch.');
  await panel.getByLabel('Passwort bei der Grand Comics Database').fill('richtig');
  await panel.getByRole('button', { name: 'Konto verbinden' }).click();
  await expect(panel.getByText('Mit Konto angemeldet: 2000 Abfragen am Tag.')).toBeVisible();
  await panel.getByRole('link', { name: /zuordnen/ }).click();
  await expect(page.getByLabel('Sprache der Ausgabe').first()).toHaveValue('de');
  await page.getByRole('button', { name: /automatisch zuordnen/ }).click();
  await expect(page.getByText('1 von 2 Büchern zugeordnet')).toBeVisible({ timeout: 15_000 });
  await page.getByRole('link', { name: 'Nachtfalke' }).click();
  await expect(page.getByRole('link', { name: 'Grand Comics Database' })).toHaveAttribute('href', 'https://www.comics.org/series/1/');

  // Von Hand, und wieder zurück
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  const match = page.getByRole('region', { name: 'Comicdaten' });
  await match.getByRole('button', { name: 'Reihe suchen' }).click();
  await expect(match.getByText('2. Auflage')).toBeVisible();
  await match.getByRole('button', { name: 'Nachtfalke (2016) auswählen' }).click();
  await expect(match.getByText('Schon übernommen')).toBeVisible();
  await expect(match.getByText('Cover weicht ab, bitte vergleichen')).toBeVisible();
  await match.getByRole('button', { name: 'Andere Reihe' }).click();
  await match.getByRole('button', { name: 'Zuordnung entfernen' }).click();
  await expect(page.getByRole('link', { name: 'Grand Comics Database' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  const all = page.getByRole('region', { name: 'Angaben aller Bücher' });
  await all.getByRole('button', { name: 'Öffnen' }).click();
  await all.getByRole('button', { name: 'Zurücksetzen' }).click();
  await expect(page.getByRole('heading', { name: 'Nachtfalke', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /Nachtfalke 001/ })).toBeVisible();

  await page.goto('/#/admin');
  await panel.getByLabel('Grand Comics Database verwenden').uncheck();
  await expect(panel.getByRole('link', { name: /zuordnen/ })).toHaveCount(0);
});

test('Comic über Comic Vine zuordnen, Angaben ändern und in die Datei schreiben', async ({ page, browser }) => {
  page.on('dialog', (dialog) => dialog.accept());
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'Comicdaten' });
  await panel.getByLabel('API-Schlüssel').fill('falsch');
  await panel.getByRole('button', { name: 'Prüfen und speichern' }).click();
  await expect(panel.getByRole('alert')).toHaveText('Comic Vine lehnt den Zugang ab.');
  await panel.getByLabel('API-Schlüssel').fill('richtig');
  await panel.getByRole('button', { name: 'Prüfen und speichern' }).click();
  await panel.getByRole('link', { name: /zuordnen/ }).click();
  await page.getByRole('button', { name: /automatisch zuordnen/ }).click();
  await expect(page.getByText('1 von 2 Büchern zugeordnet')).toBeVisible({ timeout: 15_000 });
  await page.getByRole('link', { name: 'Nachtfalke' }).click();
  await expect(page.getByRole('link', { name: /Nr. 1: Folge 1/ })).toBeVisible();

  // Das Heft mit abweichendem Cover von Hand
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByRole('button', { name: 'Reihe suchen' }).click();
  await page.getByRole('button', { name: 'Nachtfalke (2016) auswählen' }).click();
  await expect(page.getByText('Cover passt')).toBeVisible();
  await expect(page.getByText('Cover weicht ab, bitte vergleichen')).toBeVisible();
  await expect.poll(() => page.locator('li.pair img').nth(1).evaluate((img) => img.naturalWidth)).toBe(200);
  await page.getByRole('button', { name: '2 Hefte übernehmen' }).click();
  await expect(page.getByRole('heading', { name: 'Nachtfalke (2016)' })).toBeVisible();
  await expect(page.getByRole('link', { name: /Nr. 2: Folge 2/ })).toBeVisible();
  await expect(page.getByText('Beispielverlag, 2016, insgesamt 12 Hefte')).toBeVisible();

  // Ein Buch ändern, schreiben, umbenennen
  await page.getByRole('button', { name: 'Angaben zu Nr. 1: Folge 1' }).click();
  await page.getByLabel('Titel', { exact: true }).fill('Der Anfang');
  await page.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByRole('link', { name: /Nr. 1: Der Anfang/ })).toBeVisible();
  await page.getByRole('button', { name: 'In die Datei schreiben' }).click();
  await expect(page.getByRole('button', { name: 'Zurücksetzen' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Datei danach benennen' }).click();
  await expect(page.getByText('Nachtfalke (2016) 001.cbz')).toBeVisible();

  // Alle Bücher auf einmal
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByRole('region', { name: 'Angaben aller Bücher' }).getByRole('button', { name: 'Öffnen' }).click();
  await page.getByRole('region', { name: 'Angaben aller Bücher' }).getByText('Weitere Angaben').click();
  await page.getByRole('region', { name: 'Angaben aller Bücher' }).getByLabel('Schlagwörter').fill('Nacht');
  await page.getByRole('region', { name: 'Angaben aller Bücher' }).getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByText('Gespeichert.')).toBeVisible();

  // Leser sehen die Angaben, aber keinen Editor.
  const other = await browser.newContext({ locale: 'de-DE' });
  const reader = await other.newPage();
  await reader.goto(page.url());
  await reader.getByRole('button', { name: 'Angaben zu Nr. 2: Folge 2' }).click();
  await expect(reader.getByText('What happens & why.')).toBeVisible();
  await expect(reader.getByText('Falke, Eule')).toBeVisible();
  await expect(reader.getByText('Nacht', { exact: true })).toBeVisible();
  await expect(reader.getByRole('button', { name: 'Speichern', exact: true })).toHaveCount(0);
  await other.close();

  await page.goto('/#/admin');
  await panel.getByRole('button', { name: 'Schlüssel entfernen' }).click();
  await expect(panel.getByLabel('API-Schlüssel')).toBeVisible();
});

test('Serie von Hand bearbeiten', async ({ page }) => {
  await login(page, '/#/admin');
  await expect(page.getByRole('heading', { name: 'Bibliothek' })).toBeVisible();
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Zwei Inseln' }).click();
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByLabel('Titel').fill('Drei Inseln');
  await page.getByLabel('Autor').fill('Aki Beispiel');
  await page.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Drei Inseln' })).toBeVisible();
  await expect(page.getByText('Aki Beispiel')).toBeVisible();

  const image = await page.evaluate(() => {
    const canvas = Object.assign(document.createElement('canvas'), { width: 500, height: 750 });
    return canvas.toDataURL('image/png').split(',')[1];
  });
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByLabel('Cover-Datei').setInputFiles({ name: 'c.png', mimeType: 'image/png', buffer: Buffer.from(image, 'base64') });
  await expect(page.locator('img.cover')).toHaveAttribute('src', /eigen-/);
  await expect.poll(() => page.locator('img.cover').evaluate((img) => img.naturalWidth)).toBe(400);

  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByRole('button', { name: 'Eigenes Cover entfernen' }).click();
  await expect(page.locator('img.cover')).not.toHaveAttribute('src', /eigen-/);
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await page.getByLabel('Titel').fill('');
  await page.getByLabel('Autor').fill('');
  await page.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Zwei Inseln' })).toBeVisible();
});

test('Doppelte Dateien suchen', async ({ page }) => {
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'Doppelte Dateien' });
  await panel.getByRole('button', { name: 'Auf dem NAS suchen' }).click();
  await expect(panel.getByText('Nichts doppelt.')).toBeVisible();
});

/** Liest einen Band von der eingerichteten Freigabe und stellt wieder zurück. */
async function readFromNas(page, panel, place) {
  await panel.getByRole('button', { name: 'Durchsuchen' }).click();
  await panel.getByRole('button', { name: 'Comics' }).click();
  await expect(panel.getByRole('button', { name: 'Vom NAS' })).toBeVisible();
  await panel.getByRole('button', { name: 'Verbinden und speichern' }).click();
  await expect(page.getByText(`${place}/Comics`, { exact: true })).toBeVisible();
  await expect(async () => {
    await page.goto('/#/');
    await page.goto('/#/library');
    await page.getByRole('link', { name: 'Vom NAS' }).click({ timeout: 1000 });
  }).toPass();
  await page.locator('a.book', { hasText: 'Band 1' }).click();
  await expect.poll(() => page.getByAltText('Seite 1', { exact: true }).evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);

  await page.goto('/#/admin');
  await expect(panel.getByLabel('Ordner in der Freigabe')).toHaveValue('Comics');
  await panel.getByLabel('Eingehängter Ordner').check();
  await panel.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByText(`${place}/Comics`, { exact: true })).toHaveCount(0);
  await expect(async () => {
    await page.goto('/#/');
    await page.goto('/#/library');
    await expect(page.getByRole('link', { name: 'Bergwacht' })).toBeVisible({ timeout: 1000 });
  }).toPass();
}

test('Mangas direkt per SMB lesen', async ({ page, baseURL }) => {
  test.skip(!fs.existsSync('/usr/sbin/smbd'), 'braucht Samba');
  const address = `127.0.0.1:${Number(new URL(baseURL).port) + 2}`;
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'NAS', exact: true });
  await panel.getByLabel('Freigabe im Netzwerk (SMB)').check();
  // Ein eingefügter Windows-Pfad verteilt sich auf die Felder.
  await panel.getByLabel('Adresse des NAS').fill(`\\\\${address}\\manga`);
  await panel.getByLabel('Benutzername am NAS').fill('root');
  await expect(panel.getByLabel('Freigabe', { exact: true })).toHaveValue('manga');
  await panel.getByLabel('Passwort am NAS').fill('falsch');
  await panel.getByRole('button', { name: 'Verbinden und speichern' }).click();
  await expect(panel.getByRole('alert')).toHaveText('Benutzername oder Passwort stimmt nicht.');
  await panel.getByLabel('Passwort am NAS').fill('nas-geheim');
  await readFromNas(page, panel, `//${address}/manga`);
});

test('Mangas direkt per NFS lesen', async ({ page }) => {
  test.skip(!fs.existsSync('/usr/bin/ganesha.nfsd'), 'braucht NFS-Ganesha');
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'NAS', exact: true });
  await panel.getByLabel('Freigabe im Netzwerk (NFS)').check();
  await panel.getByLabel('Adresse des NAS').fill('127.0.0.1:/gibt/es/nicht');
  await panel.getByLabel('Benutzer-ID am NAS').click();
  await expect(panel.getByLabel('Freigabe', { exact: true })).toHaveValue('/gibt/es/nicht');
  await panel.getByRole('button', { name: 'Verbinden und speichern' }).click();
  // Die Meldung nennt, was das NAS anbietet.
  await expect(panel.getByRole('alert')).toContainText('Vorhanden: /');
  const share = (await panel.getByRole('alert').textContent()).split('Vorhanden: ')[1].trim();
  await panel.getByLabel('Freigabe', { exact: true }).fill(share);
  await readFromNas(page, panel, `//127.0.0.1${share}`);
});

test('Leserichtung einer Serie festlegen', async ({ page }) => {
  await login(page);
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Papierkraniche' }).click();
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  const choice = page.getByLabel('Leserichtung');
  await expect(choice).toHaveValue('');
  await choice.selectOption('ltr');
  await page.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByText('Gespeichert.')).toBeVisible();
  await page.goto('/#/');
  const line = (name) => page.getByRole('region', { name, exact: true });
  await expect(line('Comics').getByRole('link', { name: 'Papierkraniche' })).toBeVisible();
  await expect(line('Mangas').getByRole('link')).toHaveCount(7);
  const [mangas, comics] = [await line('Mangas').boundingBox(), await line('Comics').boundingBox()];
  expect(comics.y).toBeGreaterThan(mangas.y + mangas.height);
  // Die Bibliothek ist genauso aufgeteilt, auch beim Suchen.
  await page.goto('/#/library');
  await expect(line('Comics').getByRole('link', { name: 'Papierkraniche' })).toBeVisible();
  await expect(line('Mangas').getByRole('link', { name: 'Bergwacht' })).toBeVisible();
  await page.getByLabel('Titel oder Autor suchen').fill('Papier');
  await expect(line('Mangas')).toHaveCount(0);
  await expect(line('Comics').getByRole('link')).toHaveCount(1);
  await expect(page.getByRole('contentinfo')).toHaveText(/^Yomibako \d+\.\d+\.\d+$/);
  await expect(line('Mangas').getByRole('link', { name: 'Papierkraniche' })).toHaveCount(0);
  await line('Comics').getByRole('link', { name: 'Papierkraniche' }).click();
  await page.locator('a.book', { hasText: 'Band 3' }).click();
  await expect(page.getByAltText('Seite 1', { exact: true })).toBeVisible();
  // Comic: rechts geht es weiter.
  await page.keyboard.press('ArrowRight');
  await expect(page.getByAltText('Seite 2', { exact: true })).toBeVisible();
  // Wer es anders mag, stellt es für sich um.
  await page.keyboard.press('m');
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await expect(choice).toHaveValue('auto');
  await choice.selectOption('rtl');
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  await page.keyboard.press('ArrowLeft');
  await expect(page.getByAltText('Seite 3', { exact: true })).toBeVisible();

  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Papierkraniche' }).click();
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await choice.selectOption('');
  await page.getByRole('button', { name: 'Speichern', exact: true }).click();
  await expect(page.getByText('Gespeichert.')).toBeVisible();
});

test('Server-Einstellungen ändern', async ({ page }) => {
  await login(page, '/#/admin');
  const panel = page.getByRole('region', { name: 'Server-Einstellungen' });
  const minutes = panel.getByRole('spinbutton', { name: 'Minuten zwischen zwei Scans' });
  const save = panel.getByRole('button', { name: 'Speichern und neu starten' });
  await expect(minutes).toHaveValue('5');
  await expect(panel.getByLabel('Datenordner')).toBeDisabled();
  await expect(save).toBeDisabled();
  await panel.getByRole('textbox', { name: 'Zweiter Ort für Sicherungen' }).fill('/gibt/es/nicht');
  await save.click();
  await expect(panel.getByRole('alert')).toContainText('/gibt/es/nicht gibt es im Container nicht');
  await panel.getByRole('textbox', { name: 'Zweiter Ort für Sicherungen' }).fill('');
  await minutes.fill('15');
  await save.click();
  await expect(page.getByText('Gespeichert. Yomibako ist neu gestartet.')).toBeVisible({ timeout: 20000 });
  await expect(minutes).toHaveValue('15');
  await expect(panel.getByText('In der .env: 5')).toBeVisible();
  await panel.getByRole('button', { name: 'Minuten zwischen zwei Scans auf den Wert der .env setzen' }).click();
  await save.click();
  await expect(panel.getByText('In der .env:')).toHaveCount(0);
  await expect(save).toBeDisabled({ timeout: 20000 });
});

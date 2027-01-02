import { expect, test } from '@playwright/test';

async function openBook(page, series, book) {
  await page.goto('/#/library');
  await page.getByRole('link', { name: series }).click();
  await page.locator('a.book', { hasText: book }).click();
  await expect(page.getByAltText('Seite 1', { exact: true })).toBeVisible();
}
const pageImage = (page, n) => page.getByAltText(`Seite ${n}`, { exact: true });

test('Lesen ohne Anmeldung, jeder Browser hat seinen eigenen Lesestand', async ({ page, browser, baseURL }) => {
  await openBook(page, 'Bergwacht', 'Band 2');
  // Manga: links tippen heißt weiter.
  const { width, height } = page.viewportSize();
  await page.mouse.click(width * 0.1, height / 2);
  await expect(pageImage(page, 2)).toBeVisible();
  await page.mouse.click(width * 0.9, height / 2);
  await expect(pageImage(page, 1)).toBeVisible();
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('ArrowLeft');
  await expect(pageImage(page, 3)).toBeVisible();
  await page.keyboard.press('b');
  await expect(page.getByText('Seite 3 gemerkt')).toBeVisible();

  await page.goto('/#/');
  await expect(page.getByText('Band 2 · Seite 3 von 12')).toBeVisible();
  await page.goto('/#/bookmarks');
  await expect(page.getByText('Band 2, Seite 3')).toBeVisible();

  // Nach dem Neuladen geht es an derselben Stelle weiter.
  await page.goto('/#/');
  await page.getByText('Band 2 · Seite 3 von 12').click();
  await expect(pageImage(page, 3)).toBeVisible();
  await page.reload();
  await expect(pageImage(page, 3)).toBeVisible();

  const other = await browser.newContext({ baseURL });
  const visitor = await other.newPage();
  await visitor.goto('/#/bookmarks');
  await expect(visitor.getByText('Noch keine Lesezeichen')).toBeVisible();
  await other.close();
});

test('Am Bandende geht es mit dem nächsten Band weiter', async ({ page }) => {
  await openBook(page, 'Zwei Inseln', 'Band 1');
  await page.keyboard.press('End');
  await expect(pageImage(page, 12)).toBeVisible();
  await page.keyboard.press(' ');
  await expect(pageImage(page, 1)).toBeVisible();
  await expect(page).toHaveTitle('Zwei Inseln – Band 2');
  await page.keyboard.press('Escape');
  await expect(page.getByText('Gelesen, 12 Seiten')).toBeVisible();
});

test('Doppelseite und Webtoon', async ({ page }) => {
  await openBook(page, 'Nachtzug Nord', 'Band 2');
  await page.keyboard.press('m');
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await page.getByLabel('Ansicht').selectOption('double');
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  await page.keyboard.press('ArrowLeft');
  await expect(pageImage(page, 2)).toBeVisible();
  await expect(pageImage(page, 3)).toBeVisible();
  // Rechts nach links: Seite 2 steht rechts von Seite 3.
  const [second, third] = [await pageImage(page, 2).boundingBox(), await pageImage(page, 3).boundingBox()];
  expect(second.x).toBeGreaterThan(third.x);

  await page.keyboard.press('m');
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await page.getByLabel('Ansicht').selectOption('webtoon');
  await expect(page.locator('.strip img')).toHaveCount(12);
});

test('Gleiche Serie vom NAS und lokal erscheint einmal', async ({ page }) => {
  await page.goto('/#/library');
  await expect(page.getByRole('link', { name: 'Papierkraniche' })).toHaveCount(1);
  await page.getByRole('link', { name: 'Papierkraniche' }).click();
  await expect(page.locator('a.book strong')).toHaveText(['Band 1', 'Band 2', 'Band 3', 'Band 4']);
});

test('Ränder abschneiden, Seiten versetzen, Übersicht', async ({ page }) => {
  await openBook(page, 'Glasstadt', 'Band 2');
  await page.keyboard.press('ArrowLeft');
  await expect(pageImage(page, 2)).toBeVisible();
  await page.keyboard.press('r');
  const cropped = (n) => page.locator(`svg[aria-label="Seite ${n}"]`);
  await expect(cropped(2)).toBeVisible();
  // Der Ausschnitt ist kleiner als die Seite, behält aber den größten Teil.
  const [x, y, w] = (await cropped(2).getAttribute('viewBox')).split(' ').map(Number);
  expect(x).toBeGreaterThan(10);
  expect(y).toBeGreaterThan(10);
  expect(w).toBeGreaterThan(700);

  await page.keyboard.press('m');
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await page.getByLabel('Ansicht').selectOption('double');
  await expect(cropped(3)).toBeVisible();
  const [a, b] = [await cropped(2).getAttribute('viewBox'), await cropped(3).getAttribute('viewBox')].map((v) => v.split(' ').slice(1).map(Number));
  expect(a[2]).toBeCloseTo(b[2], 1); // beide Hälften gleich hoch
  // Alle Knöpfe passen auf den Bildschirm, auch am Handy.
  for (const button of await page.locator('.bar button, .bar select').all()) {
    const box = await button.boundingBox();
    expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize().width);
  }
  await page.getByRole('button', { name: 'Um eine Seite versetzen' }).click();
  await expect(cropped(3)).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  await page.keyboard.press('ArrowLeft');
  await expect(cropped(3)).toBeVisible();
  await expect(cropped(4)).toBeVisible();
  await page.keyboard.press('b');
  await expect(page.getByText('Seite 4 gemerkt')).toBeVisible();

  // Alles bleibt nach dem Neuladen.
  await page.reload();
  await expect(cropped(3)).toBeVisible();
  await expect(cropped(4)).toBeVisible();

  await page.keyboard.press('o');
  const overview = page.getByRole('dialog', { name: 'Seitenübersicht' });
  await expect(overview.locator('[aria-current]')).toHaveCount(2);
  await expect(overview.getByText('Gemerkt')).toBeVisible();
  await expect.poll(() => overview.getByAltText('Zu Seite 9').evaluate((img) => img.naturalWidth)).toBe(200);
  await overview.getByAltText('Zu Seite 9').click();
  await expect(cropped(9)).toBeVisible();
  await expect(overview).toHaveCount(0);
});

test('„Weiterlesen“ bearbeiten', async ({ page }) => {
  const item = (name) => page.getByRole('group', { name });
  for (const [series, book] of [['Bergwacht', 'Band 1'], ['Bergwacht', 'Band 3'], ['Zwei Inseln', 'Band 2']]) {
    await openBook(page, series, book);
    await page.keyboard.press('ArrowLeft');
    await expect(pageImage(page, 2)).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByText('Seite 2 von 12').first()).toBeVisible();
  }
  await page.goto('/#/');
  await page.getByRole('button', { name: 'Bearbeiten' }).click();
  await item('Bergwacht, Band 1').getByRole('button', { name: 'Ausblenden' }).click();
  await expect(item('Bergwacht, Band 1')).toHaveCount(0);
  await item('Zwei Inseln, Band 2').getByRole('button', { name: 'Gelesen' }).click();
  await expect(item('Zwei Inseln, Band 2')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Als Nächstes' })).toBeVisible();
  page.once('dialog', (dialog) => dialog.accept());
  await item('Bergwacht, Band 3').getByRole('button', { name: 'Zurücksetzen' }).click();
  await expect(page.getByRole('heading', { name: 'Weiterlesen' })).toHaveCount(0);

  // Öffnen holt ein ausgeblendetes Buch an der alten Stelle zurück.
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Bergwacht' }).click();
  await page.locator('a.book', { hasText: 'Band 1' }).click();
  await expect(pageImage(page, 2)).toBeVisible();
  await page.keyboard.press('Escape');
  await page.goto('/#/');
  await expect(page.getByText('Band 1 · Seite 2 von 12')).toBeVisible();
});

test('Die Bibliothek lädt nur bei Änderungen neu', async ({ page }) => {
  let calls = 0;
  page.on('request', (request) => (calls += request.url().includes('/api/series?')));
  await page.goto('/#/library');
  await expect(page.getByRole('link', { name: 'Bergwacht' })).toBeVisible();
  await page.waitForTimeout(1000);
  expect(calls).toBe(1);
  await page.getByLabel('Titel oder Autor suchen').fill('Zwei');
  await expect(page.getByRole('link', { name: 'Bergwacht' })).toHaveCount(0);
  await page.waitForTimeout(500);
  expect(calls).toBe(2);
});

test('Bibliothek: ganzer Name unter der Maus, vom Ende zurück zum Anfang', async ({ page }) => {
  const button = page.getByRole('button', { name: 'Zum Anfang' });
  await page.setViewportSize({ width: 400, height: 500 });
  await page.goto('/#/library');
  await expect(page.getByRole('link', { name: 'Papierkraniche' })).toHaveAttribute('title', 'Papierkraniche');
  await button.scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => scrollY)).toBeGreaterThan(300);
  await button.click();
  expect(await page.evaluate(() => scrollY)).toBe(0);
  // Passt alles auf den Bildschirm, braucht es den Knopf nicht.
  await page.getByRole('searchbox').fill('Bergwacht');
  await expect(button).toHaveCount(0);
});

test('Offline lesen und den Lesestand nachtragen', async ({ page, context }) => {
  await page.goto('/#/library');
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.getByRole('link', { name: 'Nachtzug Nord' }).click();
  await page.getByRole('button', { name: 'Band 1: Offline speichern' }).click();
  await expect(page.getByRole('button', { name: 'Band 1: Offline entfernen' })).toBeVisible();

  await context.setOffline(true);
  await page.goto('/#/');
  await page.reload();
  await expect(page.getByText('Keine Verbindung zum Server.')).toBeVisible();
  await expect.poll(() => page.locator('main img').evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);

  await page.getByRole('link', { name: 'Nachtzug Nord' }).click();
  await expect(pageImage(page, 1)).toBeVisible();
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('ArrowLeft');
  await expect(pageImage(page, 3)).toBeVisible();
  await expect.poll(() => pageImage(page, 3).evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page.keyboard.press('o');
  await expect.poll(() => page.getByAltText('Zu Seite 5').evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await page.keyboard.press('Escape');
  // Auch nach einem Neustart ohne Verbindung geht es an derselben Stelle weiter.
  await page.reload();
  await expect(pageImage(page, 3)).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByText('Band 1 · Seite 3 von 12')).toBeVisible();

  const sent = page.waitForResponse((r) => r.url().endsWith('/progress') && r.ok());
  await context.setOffline(false);
  await sent;
  await page.goto('/#/');
  await expect(page.getByText('Band 1 · Seite 3 von 12')).toBeVisible();

  await page.getByRole('link', { name: 'Offline' }).click();
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Nachtzug Nord, Band 1 entfernen' }).click();
  await expect(page.getByText('Noch nichts gespeichert.')).toBeVisible();
  expect(await page.evaluate(async () => (await caches.keys()).filter((name) => name.includes('book')))).toEqual([]);
});

test('Helligkeit und Sepia gelten auf diesem Gerät', async ({ page }) => {
  await openBook(page, 'Bergwacht', 'Band 2');
  await page.keyboard.press('m');
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await page.getByLabel('Farbton').selectOption('sepia');
  await page.getByLabel('Helligkeit').fill('50');
  await expect(page.getByText('Helligkeit, 50 %')).toBeVisible();
  await expect(page.locator('.dim')).toHaveCSS('opacity', '0.5');
  // Die Farbflächen dürfen das Tippen nicht abfangen.
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await page.keyboard.press('Escape');
  const { width, height } = page.viewportSize();
  await page.mouse.click(width * 0.1, height / 2);
  await expect(pageImage(page, 2)).toBeVisible();
  await page.reload();
  await expect(pageImage(page, 2)).toBeVisible();
  await expect(page.locator('.sepia')).toHaveCount(1);
  await page.keyboard.press('s');
  await expect(page.locator('.sepia')).toHaveCount(0);
});

test('Favoriten und Leselisten', async ({ page }) => {
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Bergwacht' }).click();
  await page.getByRole('button', { name: 'Zu Favoriten' }).click();
  await expect(page.getByRole('button', { name: '★ Favorit' })).toBeVisible();
  const dialog = page.getByRole('dialog');
  await page.getByRole('button', { name: 'Auf Leseliste' }).click();
  await dialog.getByLabel('Was').selectOption('Band 3');
  await dialog.getByLabel('Name der Liste').fill('Urlaub');
  await dialog.getByRole('button', { name: 'Hinzufügen' }).click();
  await expect(page.getByText('Zu „Urlaub“ hinzugefügt.')).toBeVisible();

  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Nachtzug Nord' }).click();
  await page.getByRole('button', { name: 'Auf Leseliste' }).click();
  await dialog.getByRole('button', { name: 'Hinzufügen' }).click();

  await page.goto('/#/lists');
  await expect(page.getByRole('link', { name: 'Bergwacht' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Nachtzug Nord' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Urlaub' }).click();
  await expect(page.locator('ol li')).toHaveCount(4);
  await page.getByRole('button', { name: 'Nachtzug Nord, Band 3 entfernen' }).click();
  await page.getByRole('button', { name: 'Nachtzug Nord, Band 1 nach oben' }).click();
  await expect(page.locator('ol li')).toHaveText([/Nachtzug Nord\s+Band 1/, /Bergwacht\s+Band 3/, /Nachtzug Nord\s+Band 2/]);

  // Am Bandende geht es in der Liste weiter, danach zurück zu ihr.
  await page.getByRole('link', { name: 'Lesen', exact: true }).click();
  await expect(pageImage(page, 1)).toBeVisible();
  await page.keyboard.press('End');
  await expect(pageImage(page, 12)).toBeVisible();
  await page.keyboard.press('ArrowLeft');
  await expect(page).toHaveTitle(/Bergwacht/);
  await expect(page).toHaveURL(/list=/);
  await page.keyboard.press('Escape');
  await expect(page).toHaveURL(/#\/lists\/\d+$/);

  page.on('dialog', (question) => question.accept());
  await page.getByRole('button', { name: 'Liste löschen' }).click();
  await expect(page.getByText('Eine Leseliste reiht')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Urlaub' })).toHaveCount(0);
});

test('Kleinere Bilder, auch beim Offline-Speichern', async ({ page, context }) => {
  await openBook(page, 'Glasstadt', 'Band 1');
  const source = (n) => pageImage(page, n).evaluate((img) => img.currentSrc);
  expect(await source(1)).not.toContain('small');
  await page.keyboard.press('m');
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await page.getByLabel('Bilder').selectOption('small');
  await expect.poll(() => source(1)).toContain('small=true');
  await expect.poll(() => pageImage(page, 1).evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  const type = await page.evaluate(async (url) => (await fetch(url)).headers.get('content-type'), await source(1));
  expect(type).toBe('image/webp');

  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Glasstadt' }).click();
  await page.getByRole('button', { name: 'Band 1: Offline speichern' }).click();
  await expect(page.getByRole('button', { name: 'Band 1: Offline entfernen' })).toBeVisible();
  await page.locator('a.book', { hasText: 'Band 1' }).click();
  await expect(pageImage(page, 1)).toBeVisible();
  // Ohne Verbindung reicht die kleine Fassung, auch wenn jetzt das Original eingestellt ist.
  await context.setOffline(true);
  await page.keyboard.press('m');
  await page.getByRole('button', { name: 'Ansicht' }).click();
  await page.getByLabel('Bilder').selectOption('original');
  await page.reload();
  await expect.poll(() => pageImage(page, 1).evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  expect(await source(1)).not.toContain('small');
  await page.keyboard.press('o');
  await expect.poll(() => page.getByAltText('Zu Seite 4').evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  await context.setOffline(false);
});

test('Serien ausblenden', async ({ page }) => {
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Rote Laternen' }).click();
  await page.getByRole('button', { name: 'Band 1 als gelesen markieren' }).click();
  await expect(page.getByRole('button', { name: 'Band 1 als ungelesen markieren' })).toBeVisible();
  await page.goto('/#/');
  await page.getByRole('button', { name: '„Als Nächstes“ bearbeiten' }).click();
  await page.getByRole('button', { name: 'Serie Rote Laternen ausblenden' }).click();
  await expect(page.getByRole('heading', { name: 'Als Nächstes' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Rote Laternen' })).toHaveCount(0);

  await page.goto('/#/library');
  await expect(page.getByRole('link', { name: 'Bergwacht' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Rote Laternen' })).toHaveCount(0);
  await page.getByLabel('Lesestatus').selectOption('hidden');
  await expect(page.getByRole('link', { name: 'Bergwacht' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Rote Laternen' }).click();
  await page.getByRole('button', { name: 'Wieder einblenden' }).click();
  await page.goto('/#/');
  await expect(page.getByRole('heading', { name: 'Als Nächstes' })).toBeVisible();
});

test('Fehlende Bände', async ({ page }) => {
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Bergwacht' }).click();
  await expect(page.getByRole('heading', { name: 'Bergwacht' })).toBeVisible();
  await expect(page.getByText(/fehlt|fehlen/)).toHaveCount(0);
  await page.goto('/#/library');
  await page.getByRole('link', { name: 'Lücke' }).click();
  await expect(page.getByText('Es fehlen die Bände 2, 4–5')).toBeVisible();
});

test('Die Schriften kommen von Yomibako selbst und sind offline dabei', async ({ page }) => {
  const problems = [];
  page.on('console', (message) => /font|content security/i.test(message.text()) && problems.push(message.text()));
  await page.goto('/#/library');
  await expect(page.getByRole('heading', { name: 'Bibliothek' })).toBeVisible();
  const loaded = (font, text) => page.evaluate(async ([f, t]) => (await document.fonts.load(f, t)).length, [font, text]);
  for (const font of ["16px 'Reggae One'", "16px 'M PLUS Rounded 1c'", "bold 16px 'M PLUS Rounded 1c'"]) {
    expect(await loaded(font, 'Größe')).toBeGreaterThan(0);
    expect(await loaded(font, '漫画')).toBeGreaterThan(0);
  }
  await expect
    .poll(() => page.evaluate(async () => (await (await caches.open('yomibako-shell')).keys()).filter((r) => r.url.endsWith('.woff2')).length))
    .toBe(3);
  expect(problems).toEqual([]);
});

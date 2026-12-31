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

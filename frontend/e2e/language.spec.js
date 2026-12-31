import { expect, test } from '@playwright/test';

test.describe('Browser auf Englisch', () => {
  test.use({ locale: 'en-US' });
  test('Oberfläche und Meldungen sind englisch', async ({ page }) => {
    await page.goto('/#/');
    await expect(page.getByRole('heading', { name: 'Recently added' })).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('lang', 'en');
    await page.goto('/#/series/999999');
    await expect(page.getByText('This series does not exist (any more).')).toBeVisible();
    await page.goto('/#/login');
    await page.getByLabel('Username').fill('niemand');
    await page.getByLabel('Password').fill('falsch');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('alert')).toHaveText('Wrong username or password.');
  });
});

test('Sprache wählen und behalten', async ({ page }) => {
  await page.goto('/#/settings');
  await page.getByLabel('Sprache').selectOption('en');
  await expect(page.getByRole('heading', { name: 'Settings' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Library' })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Language')).toHaveValue('en');
  await page.getByLabel('Language').selectOption('de');
  await expect(page.getByRole('heading', { name: 'Einstellungen' })).toBeVisible();
});

import { expect, test } from '@playwright/test'

test('public sample is reachable by keyboard on a mobile viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/', { waitUntil: "domcontentloaded" })
  await expect(page.getByText('PUBLIC DEMONSTRATION · SIMULATED OUTPUTS')).toBeVisible()
  const start = page.getByRole('button', { name: /run the sample workflow/i })
  await start.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: /your mess/i })).toBeVisible()
  await page.getByRole('button', { name: /go to receipt/i }).click()
  await page.getByRole('button', { name: /run \+ print trace/i }).click()
  await expect(page.getByText(/payment → revenue signal/i)).toBeVisible()
  const excess = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  expect(excess).toBeLessThanOrEqual(2)
})

test('authenticated run shows the persisted approval, recovery and receipt', async ({ page }) => {
  const token = process.env.IX_BROWSER_TOKEN
  const runId = process.env.IX_BROWSER_RUN_ID
  test.skip(!token || !runId, 'requires a signed local token and a pending fixture run')
  await page.goto('/?runtime', { waitUntil: "domcontentloaded" })
  await page.getByLabel('Access token').fill(token!)
  await page.getByRole('button', { name: 'Connect', exact: true }).click()
  await page.getByLabel("Recent runs").selectOption(runId!)
  await expect(page.getByText(runId!, { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Compile plan' }).click()
  await expect(page.getByRole('link', { name: 'stripe documentation' }).first()).toBeVisible()
  await expect(page.getByText('Decision: pending')).toBeVisible()
  await page.getByLabel('Test fault').selectOption('rate-limit')
  await page.getByRole('button', { name: 'Schedule test fault' }).click()
  await expect(page.getByText(/fixture configured/)).toBeVisible()
  await page.getByRole('button', { name: 'Approve once' }).click()
  await expect(page.getByText('Decision: approved')).toBeVisible()
  await expect(page.getByText('Workflow status: completed')).toBeVisible()
  await expect(page.getByText(/retry scheduled/)).toBeVisible()
  await expect(page.getByText(/slack · attempt 1 · succeeded/)).toBeVisible()
})

import { expect, test, type Page } from '@playwright/test'

async function openApproval(page: Page) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Run the sample workflow' }).click()
  await page.getByRole('button', { name: 'Review the workflow' }).click()
  await page.getByRole('button', { name: 'Review the CRM update' }).click()
}

function receiptFact(page: Page, label: string) {
  return page.locator('.tour-results > div').filter({ has: page.getByText(label, { exact: true }) })
}

test('public sample approval is reachable by keyboard at a narrow width with reduced motion', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await expect(page.getByText('Simulated data · No login')).toBeInViewport()
  await expect(page.getByText(/Follow a Stripe test payment/)).toBeInViewport()

  const start = page.getByRole('button', { name: 'Run the sample workflow' })
  await expect(start).toBeInViewport()
  await page.keyboard.press('Tab')
  await expect(start).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Sample Stripe payment' })).toBeFocused()

  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Review the workflow' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Review the workflow' })).toBeFocused()

  await page.keyboard.press('Tab')
  await expect(page.getByText('API documentation and technical details')).toBeFocused()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Review the HubSpot update' })).toBeFocused()
  await expect(page.getByText('No payment recorded', { exact: true })).toBeVisible()
  await expect(page.getByText('pi_sample_01', { exact: true })).toBeVisible()

  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Approve CRM update' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Test a failure or duplicate' })).toBeFocused()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'View receipt', exact: true })).toBeFocused()
  await page.keyboard.press('Enter')

  await expect(page.getByRole('heading', { name: 'Simulated execution receipt' })).toBeFocused()
  await expect(receiptFact(page, 'Order')).toContainText('1 created')
  await expect(receiptFact(page, 'HubSpot update')).toContainText('Recorded pi_sample_01')
  await expect(receiptFact(page, 'Slack notification')).toContainText('1 sent')
  const excess = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  expect(excess).toBeLessThanOrEqual(1)
})

test('public sample rejection skips HubSpot and Slack and retains one order', async ({ page }) => {
  await openApproval(page)
  await page.getByRole('button', { name: 'Check run so far' }).click()
  await expect(receiptFact(page, 'Order')).toContainText('1 created')
  await expect(receiptFact(page, 'HubSpot update')).toContainText('Pending approval')
  await expect(receiptFact(page, 'Slack notification')).toContainText('Waiting')
  await page.getByRole('button', { name: 'Continue to approval' }).click()

  await page.getByRole('button', { name: 'Reject update' }).click()
  await expect(page.getByRole('button', { name: 'Simulate a rate limit' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Resend this payment' }).click()
  await page.getByRole('button', { name: 'View receipt', exact: true }).click()

  await expect(receiptFact(page, 'Order')).toContainText('1 created')
  await expect(receiptFact(page, 'HubSpot update')).toContainText('Skipped')
  await expect(receiptFact(page, 'Slack notification')).toContainText('Skipped')
  await expect(receiptFact(page, 'Duplicate delivery')).toContainText('existing order reused')
})

test('public sample records one retry and one duplicate on the same run and clears them on restart', async ({ page }) => {
  await openApproval(page)
  await page.getByRole('button', { name: 'Approve CRM update' }).click()
  const rateLimit = page.getByRole('button', { name: 'Simulate a rate limit' })
  const resend = page.getByRole('button', { name: 'Resend this payment' })
  await rateLimit.evaluate((button: HTMLButtonElement) => { button.click(); button.click() })
  await resend.evaluate((button: HTMLButtonElement) => { button.click(); button.click() })
  await expect(page.getByText('Duplicate recognized. This run still has one order.')).toBeVisible()
  await page.getByRole('button', { name: 'View receipt', exact: true }).click()

  await expect(page.getByText(/Step 5 of 5 · Run 01/)).toBeVisible()
  await expect(receiptFact(page, 'Order')).toContainText('1 created')
  await expect(receiptFact(page, 'Retry')).toContainText('retry succeeded')
  await expect(page.getByText(/attempt 1 hit a temporary rate limit/)).toHaveCount(1)
  await expect(page.getByText(/attempt 2 succeeded/)).toHaveCount(1)
  await expect(page.getByText(/Duplicate payment recognized/)).toHaveCount(1)
  await expect(receiptFact(page, 'Slack notification')).toContainText('1 sent')
  await page.getByRole('button', { name: 'Start over' }).click()

  await expect(page.getByText(/Step 1 of 5 · Run 02/)).toBeVisible()
  await page.getByRole('button', { name: 'Check run so far' }).click()
  await expect(receiptFact(page, 'HubSpot update')).toContainText('Pending approval')
  await expect(receiptFact(page, 'Retry')).toContainText('No rate limit simulated')
  await expect(receiptFact(page, 'Duplicate delivery')).toContainText('No duplicate resent')
  await expect(page.getByText(/attempt 1 hit a temporary rate limit/)).toHaveCount(0)
})

test('public sample links to benchmark evidence from the landing page and the receipt', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'View engineering evidence' }).click()
  await expect(page.getByRole('heading', { name: 'Engineering evidence' })).toBeInViewport()
  for (const [label, path] of [
    ['Benchmark report', '/docs/SCALING.md'],
    ['Raw benchmark data', '/docs/benchmarks/scaling'],
    ['Passing workflow verification', '/actions/runs/46274961055'],
    ['Architecture case study', '/docs/CASE_STUDY.md'],
  ]) {
    const href = await page.getByRole('link', { name: label }).getAttribute('href')
    expect(href).toMatch(/^https:\/\/github\.com\/aahanaahir22\/integratex\//)
    expect(href?.endsWith(path)).toBe(true)
  }

  await openApproval(page)
  await page.getByRole('button', { name: 'Reject update' }).click()
  await page.getByRole('button', { name: 'View receipt', exact: true }).click()
  await page.getByRole('link', { name: 'View engineering evidence' }).last().click()
  await expect(page.getByRole('heading', { name: 'Engineering evidence' })).toBeInViewport()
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

import { expect, test } from '@playwright/test'

test('Clerk connects the operator console without pasting a token', async ({ page }) => {
  await page.route('https://clerk.example.test/npm/@clerk/ui@1/dist/ui.browser.js', (route) =>
    route.fulfill({ contentType: 'application/javascript', headers: { 'access-control-allow-origin': '*' },
      body: 'window.__internal_ClerkUICtor = class {}' }))
  await page.route('https://clerk.example.test/npm/@clerk/clerk-js@6/dist/clerk.browser.js', (route) =>
    route.fulfill({ contentType: 'application/javascript', headers: { 'access-control-allow-origin': '*' }, body: `
      let listen;
      window.Clerk = {
        load: async () => {},
        addListener: (callback) => { listen = callback; return () => { listen = undefined; }; },
        openSignIn() {
          this.session = { id: 'test-session', getToken: async ({ template }) =>
            template === 'integratex-staging' ? 'clerk-fixture-token' : null };
          listen({ session: this.session });
        },
        signOut: async function () { this.session = null; listen({ session: null }); },
      };
    ` }))
  await page.route('**/api/runtime/runs', (route) => {
    if (route.request().headers().authorization !== 'Bearer clerk-fixture-token') {
      return route.fulfill({ status: 401, json: { detail: 'Token required' } })
    }
    return route.fulfill({ json: [] })
  })

  await page.goto('/?runtime')
  const signIn = page.getByRole('button', { name: 'Sign in with Clerk' })
  await expect(page.getByLabel('Access token')).toHaveCount(0)
  const apiResponse = page.waitForResponse((response) => response.url().endsWith('/api/runtime/runs'))
  await signIn.click()
  expect((await apiResponse).status()).toBe(200)
  await expect(page.getByText('No runs available.')).toBeVisible()
  await page.getByRole('button', { name: 'Disconnect' }).click()
  await expect(signIn).toBeVisible()
})

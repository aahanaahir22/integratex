interface ClerkSession {
  id: string
  getToken(options: { template: string }): Promise<string | null>
}

interface ClerkClient {
  session?: ClerkSession | null
  load(options: { ui: { ClerkUI: unknown } }): Promise<void>
  addListener(callback: (resources: { session?: ClerkSession | null }) => void): () => void
  openSignIn(options: { forceRedirectUrl: string }): void
  signOut(): Promise<void>
}

const clerkWindow = window as Window & { Clerk?: ClerkClient; __internal_ClerkUICtor?: unknown }
const publishableKey = import.meta.env.VITE_STAGING_CLERK_PUBLISHABLE_KEY as string | undefined
export const clerkConfigured = Boolean(publishableKey)

function loadScript(src: string, key?: string) {
  return new Promise<void>((resolve, reject) => {
    const script = document.createElement('script')
    script.src = src
    script.crossOrigin = 'anonymous'
    if (key) script.dataset.clerkPublishableKey = key
    script.onload = () => resolve()
    script.onerror = () => {
      script.remove()
      reject(new Error('Could not load Clerk sign-in. Check your connection and try again.'))
    }
    document.head.append(script)
  })
}

async function initializeClerk() {
  const encoded = publishableKey?.match(/^pk_(?:test|live)_([A-Za-z0-9+/]+={0,2})$/)?.[1]
  const domain = encoded && atob(encoded)
  if (!domain || !/^(?:[a-z\d-]+\.)+[a-z\d-]+\$$/i.test(domain)) {
    throw new Error('Check the staging Clerk publishable key.')
  }
  const cdn = `https://${domain.slice(0, -1)}/npm/@clerk`
  if (!clerkWindow.__internal_ClerkUICtor) await loadScript(`${cdn}/ui@1/dist/ui.browser.js`)
  if (!clerkWindow.Clerk) await loadScript(`${cdn}/clerk-js@6/dist/clerk.browser.js`, publishableKey)
  if (!clerkWindow.Clerk || !clerkWindow.__internal_ClerkUICtor) {
    throw new Error('Clerk sign-in could not start.')
  }
  await clerkWindow.Clerk.load({ ui: { ClerkUI: clerkWindow.__internal_ClerkUICtor } })
  return clerkWindow.Clerk
}

let initialization: Promise<ClerkClient> | undefined

export function loadStagingClerk() {
  initialization ??= initializeClerk().catch((error) => {
    initialization = undefined
    throw error
  })
  return initialization
}

export async function getStagingToken() {
  const clerk = await loadStagingClerk()
  const token = await clerk.session?.getToken({ template: 'integratex-staging' })
  if (!token) throw new Error('Clerk did not issue a staging access token. Check your operator account and try signing in again.')
  return token
}

import { useEffect, useState, type FormEvent } from 'react'
import { clerkConfigured, getStagingToken, loadStagingClerk } from './stagingClerk'

const example = 'When Stripe payment succeeds, save the order in PostgreSQL, update the existing HubSpot contact after approval, and notify the sales team in Slack.'
const stations = [['intake', 'Intake'], ['scanner', 'Evidence scanner'], ['route', 'Routing yard'], ['guard', 'Human guard'], ['chaos', 'Failure lab'], ['receipt', 'Receipt']]

interface Operation {
  id: string
  connector: string
  source: string
  dependsOn: string[]
  permissionStatus: string
}

interface Run {
  id: string
  status: string
  step: string
  connectorMode: 'stub' | 'provider'
}

interface Receipt extends Run {
  version: string
  queueDueAt: string | null
  operations: Operation[]
  order: { amountMinor: number; currency: string } | null
  approval: {
    status: string
    change: { recordId: string; field: string; before: string | null; after: string }
  } | null
  attempts: { step: string; number: number; status: string; detail: string; startedAt: string; finishedAt: string | null }[]
  events: { kind: string; at: string; step?: string; reason?: string }[]
}

interface Compiled {
  operations: Operation[]
  executionBinding: string
}

function statusLabel(status: string) {
  return status.replaceAll('_', ' ')
}

function at(value: string) {
  return new Date(value).toLocaleTimeString([], { hour12: false })
}

async function request<T>(path: string, manualToken: string, init?: RequestInit): Promise<T> {
  const token = clerkConfigured ? await getStagingToken() : manualToken
  let response: Response
  try {
    response = await fetch(`/api/runtime/${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(8000),
    })
  } catch {
    throw new Error('The runtime is unavailable. Check the connection and try again.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || data === null) {
    const detail = data?.detail
    throw new Error(typeof detail === 'string' ? detail : detail?.message ?? 'The runtime could not complete this request.')
  }
  return data as T
}

export function RuntimeConsole() {
  const [token, setToken] = useState('')
  const [tokenInput, setTokenInput] = useState('')
  const [clerkSession, setClerkSession] = useState('')
  const [runs, setRuns] = useState<Run[]>([])
  const [selected, setSelected] = useState('')
  const [receipt, setReceipt] = useState<Receipt | null>(null)
  const [compiled, setCompiled] = useState<Compiled | null>(null)
  const [prompt, setPrompt] = useState(example)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [action, setAction] = useState(false)
  const [fixture, setFixture] = useState('')
  const connected = clerkConfigured ? Boolean(clerkSession) : Boolean(token)

  useEffect(() => {
    if (!clerkConfigured) return
    let active = true
    let unsubscribe: (() => void) | undefined
    void loadStagingClerk().then((clerk) => {
      if (!active) return
      unsubscribe = clerk.addListener(({ session }) => setClerkSession(session?.id ?? ''))
    }).catch(() => {
      if (active) setError('Clerk could not start. Try the sign-in button to reconnect.')
    })
    return () => {
      active = false
      unsubscribe?.()
    }
  }, [])

  useEffect(() => {
    if (!connected) {
      setSelected('')
      setReceipt(null)
      setRuns([])
      setCompiled(null)
      return
    }
    let active = true
    let timer = 0
    async function refresh() {
      try {
        const items = await request<Run[]>('runs', token)
        const id = selected || items[0]?.id
        const current = id ? await request<Receipt>(`runs/${id}`, token) : null
        if (!active) return
        setRuns(items)
        setReceipt(current)
        setLoading(false)
        if (id && !selected) setSelected(id)
      } catch (error) {
        if (!active) return
        setReceipt(null)
        setLoading(false)
        setError((error as Error).message)
      }
      if (active) timer = window.setTimeout(refresh, 1500)
    }
    void refresh()
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [connected, clerkSession, token, selected])

  async function clerkSignIn() {
    setError('')
    try {
      const clerk = await loadStagingClerk()
      if (clerk.session) setClerkSession(clerk.session.id)
      else clerk.openSignIn({ forceRedirectUrl: window.location.href })
    } catch (error) {
      setError((error as Error).message)
    }
  }

  async function disconnect() {
    setError('')
    try {
      if (clerkConfigured) await (await loadStagingClerk()).signOut()
      else setToken('')
    } catch {
      setError('Clerk could not sign out. Try again.')
    }
  }

  function signIn(event: FormEvent) {
    event.preventDefault()
    setError('')
    setLoading(true)
    setToken(tokenInput.trim())
    setTokenInput('')
  }

  async function compile(event: FormEvent) {
    event.preventDefault()
    setAction(true)
    setError('')
    setCompiled(null)
    try {
      setCompiled(await request<Compiled>('workflows', token, { method: 'POST', body: JSON.stringify({ prompt }) }))
    } catch (error) {
      setError((error as Error).message)
    } finally {
      setAction(false)
    }
  }

  async function runAction(path: string) {
    setAction(true)
    setError('')
    try {
      await request(path, token, { method: 'POST' })
      if (!selected) return
      setReceipt(await request<Receipt>(`runs/${selected}`, token))
    } catch (error) {
      setError((error as Error).message)
    } finally {
      setAction(false)
    }
  }

  const operations = compiled?.operations ?? receipt?.operations ?? []
  const activeReceipt = receipt?.id === selected ? receipt : null
  const change = activeReceipt?.approval?.change
  const recentEvents = activeReceipt?.events.slice().reverse()
  const lastSuccess = recentEvents?.find((event) => event.kind === 'step_succeeded')
  const lastIssue = recentEvents?.find((event) => event.kind === 'retry_scheduled' || event.kind === 'step_stopped')
  const queueSeconds = activeReceipt?.queueDueAt
    ? Math.round((Date.now() - Date.parse(activeReceipt.queueDueAt)) / 1000)
    : null

  return (
    <main className="runtime-console">
      <header className="runtime-header">
        <a href={window.location.pathname}>IntegrateX</a>
        <span>Authenticated runtime · Stripe test events</span>
      </header>
      <h1>Factory operations</h1>
      {error && <p className="runtime-error" role="alert">{error}</p>}
      {!connected ? clerkConfigured ? <section className="runtime-card">
        <h2>Connect to staging</h2>
        <button type="button" onClick={() => void clerkSignIn()}>Sign in with Clerk</button>
      </section> : <form className="runtime-card" onSubmit={signIn}>
        <h2>Connect to the runtime</h2>
        <label htmlFor="runtime-token">Access token</label>
        <input id="runtime-token" type="password" autoComplete="off" value={tokenInput} required
          onChange={(event) => setTokenInput(event.target.value)} />
        <button type="submit">Connect</button>
      </form> : <>
        <nav aria-label="Factory stations" className="runtime-nav">
          {stations.map(([id, name]) => <a key={id} href={`#${id}`}>{name}</a>)}
          <button type="button" onClick={() => void disconnect()}>Disconnect</button>
        </nav>
        {loading && <p role="status">Connecting to the runtime…</p>}
        <section id="intake" className="runtime-card">
          <h2>Intake</h2>
          <form onSubmit={compile}>
            <label htmlFor="runtime-prompt">Describe the workflow</label>
            <textarea id="runtime-prompt" value={prompt} maxLength={2000} rows={3}
              onChange={(event) => setPrompt(event.target.value)} />
            <button type="submit" disabled={action || loading}>Compile plan</button>
          </form>
          <p>Send a signed test webhook to start a run. Compiling a plan previews its operations.</p>
          <label htmlFor="runtime-run">Recent runs</label>
          <select id="runtime-run" value={selected} onChange={(event) => { setReceipt(null); setSelected(event.target.value) }}>
            <option value="">{loading ? 'Loading runs…' : 'Select a run'}</option>
            {runs.map((run) => <option value={run.id} key={run.id}>{run.id} · {statusLabel(run.status)}</option>)}
          </select>
          {!loading && !runs.length && <p>No runs available.</p>}
        </section>
        <section id="scanner" className="runtime-card">
          <h2>Evidence scanner</h2>
          {operations.length ? <ul>{operations.map((node) => <li key={node.id}>
            <strong>{node.id}</strong> · <a href={node.source} target="_blank" rel="noreferrer">{node.connector} documentation</a> · {node.permissionStatus}
          </li>)}</ul> : <p>Compile a plan or select a run to inspect evidence.</p>}
        </section>
        <section id="route" className="runtime-card">
          <h2>Routing yard</h2>
          {operations.length ? <ol>{operations.map((node) => <li key={node.id}>{node.id}
            {node.dependsOn.length ? ` after ${node.dependsOn.join(', ')}` : ''}
          </li>)}</ol> : <p>No route selected.</p>}
        </section>
        <section id="guard" className="runtime-card">
          <h2>Human guard</h2>
          {change ? <>
            <p>Contact <code>{change.recordId}</code> · {change.field}</p>
            <p><del>{change.before ?? '(empty)'}</del> → <strong>{change.after}</strong></p>
            <p role="status">Decision: {activeReceipt?.approval?.status}</p>
            {activeReceipt?.approval?.status === 'pending' && <div className="runtime-actions">
              <button type="button" disabled={action} onClick={() => void runAction(`runs/${selected}/decision/approved`)}>Approve once</button>
              <button type="button" disabled={action} onClick={() => void runAction(`runs/${selected}/decision/rejected`)}>Reject</button>
            </div>}
          </> : <p>No approval is recorded for the selected run.</p>}
        </section>
        <section id="chaos" className="runtime-card">
          <h2>Failure lab</h2>
          <p>Retries and reconciliations appear here when the worker records them.</p>
          {import.meta.env.VITE_RUNTIME_FAULTS === 'true' && activeReceipt?.connectorMode === 'stub'
            && activeReceipt.status === 'waiting_approval' && <div className="runtime-actions">
              <select aria-label="Test fault" value={fixture} onChange={(event) => setFixture(event.target.value)}>
                <option value="">Choose a test fault</option>
                <option value="rate-limit">Provider rate limit</option>
              <option value="rate-limit-persistent">Rate limit until replay</option>
                <option value="timeout">Timeout after CRM write</option>
                <option value="permanent">Permanent failure</option>
              </select>
              <button type="button" disabled={!fixture || action} onClick={() => void runAction(`runs/${selected}/fault/${fixture}`)}>Schedule test fault</button>
            </div>}
          <ul>{activeReceipt?.events.filter((event) => /retry|reconciliation|interrupted|stopped|fixture/.test(event.kind))
            .map((event, index) => <li key={index}>{at(event.at)} · {statusLabel(event.kind)} {event.step}</li>)}</ul>
          {activeReceipt?.status === 'failed' && <button type="button" disabled={action} onClick={() => void runAction(`runs/${selected}/replay`)}>Replay failed step</button>}
        </section>
        <section id="receipt" className="runtime-card">
          <h2>Execution receipt</h2>
          {activeReceipt ? <>
            <p role="status">Workflow status: {statusLabel(activeReceipt.status)}</p>
            <dl>
              <dt>Run</dt><dd><code>{activeReceipt.id}</code></dd>
              <dt>Last successful step</dt><dd>{lastSuccess?.step ?? 'None recorded'}</dd>
              <dt>Latest retry or stop reason</dt><dd>{lastIssue?.reason ? statusLabel(lastIssue.reason) : 'None recorded'}</dd>
              <dt>Queue wait</dt><dd>{queueSeconds === null ? 'No active queue entry' :
                queueSeconds < 0 ? `Eligible in ${-queueSeconds} s` : `${queueSeconds} s since eligible`}</dd>
              <dt>Human action</dt><dd>{activeReceipt.approval?.status === 'pending' ? 'Approval required' :
                activeReceipt.status === 'review' ? 'Review provider outcome' : 'None required'}</dd>
              <dt>Version</dt><dd>{activeReceipt.version}</dd>
              <dt>Connectors</dt><dd>{activeReceipt.connectorMode === 'stub' ? 'Controlled test stubs' : 'Provider test accounts'}</dd>
              <dt>Order</dt><dd>{activeReceipt.order ? `${activeReceipt.order.amountMinor} minor units · ${activeReceipt.order.currency.toUpperCase()}` : 'Pending'}</dd>
            </dl>
            <ol>{activeReceipt.attempts.map((attempt) => <li key={`${attempt.step}-${attempt.number}`}>
              {at(attempt.startedAt)} · {attempt.step} · attempt {attempt.number} · {statusLabel(attempt.status)}
              {attempt.detail ? ` · ${statusLabel(attempt.detail)}` : ''}
            </li>)}</ol>
          </> : <p>Select a run to read its persisted receipt.</p>}
        </section>
      </>}
    </main>
  )
}

import { useLayoutEffect, useReducer, useRef, useState } from 'react'
import { Box, FileText, GitBranch, ShieldCheck, Wrench } from 'lucide-react'
import { evidence } from '../evidence'

const stations = [
  { label: 'Payment', title: 'Sample Stripe payment', icon: Box },
  { label: 'Workflow', title: 'Review the workflow', icon: GitBranch },
  { label: 'Approval', title: 'Review the HubSpot update', icon: ShieldCheck },
  { label: 'Retry & replay', title: 'Try a failure or replay', icon: Wrench },
  { label: 'Receipt', title: 'Simulated execution receipt', icon: FileText },
] as const

const receiptStep = stations.length - 1
const sample = {
  amount: '$129.00 USD',
  contact: 'Jordan Lee',
  field: 'Last test payment',
  before: 'No payment recorded',
}

type Decision = 'pending' | 'approved' | 'rejected'
type Run = {
  number: number
  stage: number
  decision: Decision
  rateLimited: boolean
  duplicate: boolean
  timeline: string[]
}
type Action =
  | { type: 'rate-limit' | 'resend' | 'finish' | 'restart' }
  | { type: 'advance'; from: 0 | 1 }
  | { type: 'decide'; decision: Exclude<Decision, 'pending'> }

function createRun(number: number): Run {
  return {
    number,
    stage: 0,
    decision: 'pending',
    rateLimited: false,
    duplicate: false,
    timeline: ['Stripe test payment received.', 'One order created. HubSpot and Slack are waiting for approval.'],
  }
}

function runLabel(run: Run) {
  return String(run.number).padStart(2, '0')
}

function paymentId(run: Run) {
  return `pi_sample_${runLabel(run)}`
}

function simulate(run: Run, action: Action): Run {
  switch (action.type) {
    case 'restart':
      return createRun(run.number + 1)
    case 'advance':
      return run.stage === action.from ? { ...run, stage: run.stage + 1 } : run
    case 'decide':
      if (run.stage !== 2) return run
      return {
        ...run,
        stage: 3,
        decision: action.decision,
        timeline: [
          ...run.timeline,
          action.decision === 'approved'
            ? 'CRM change approved for Jordan Lee.'
            : 'CRM change rejected. HubSpot and Slack skipped.',
        ],
      }
    case 'rate-limit':
      return run.stage === 3 && run.decision === 'approved' && !run.rateLimited
        ? {
            ...run,
            rateLimited: true,
            timeline: [
              ...run.timeline,
              'HubSpot attempt 1 hit a temporary rate limit (HTTP 429).',
              'IntegrateX scheduled a retry.',
              `HubSpot attempt 2 succeeded. Recorded ${paymentId(run)}.`,
            ],
          }
        : run
    case 'resend':
      if (run.stage !== 3 || run.duplicate) return run
      return {
        ...run,
        duplicate: true,
        timeline: [...run.timeline, 'Duplicate payment recognized. The existing run and order were reused.'],
      }
    case 'finish':
      if (run.stage !== 3) return run
      return {
        ...run,
        stage: receiptStep,
        timeline: run.decision === 'rejected' ? run.timeline : [
          ...run.timeline,
          ...(run.rateLimited ? [] : [`HubSpot updated. Recorded ${paymentId(run)}.`]),
          'One Slack notification sent.',
        ],
      }
  }
}

function Receipt({ run }: { run: Run }) {
  const completed = run.stage === receiptStep
  const crm = run.decision === 'rejected' ? 'Rejected · skipped' : completed || run.rateLimited ? 'Approved · updated' : run.decision === 'approved' ? 'Approved · awaiting execution' : 'Pending approval'
  const slack = run.decision === 'rejected' ? 'Skipped' : completed ? '1 sent' : run.decision === 'pending' ? 'Waiting for approval' : run.rateLimited ? 'Waiting for run completion' : 'Waiting for the HubSpot update'

  return (
    <>
      <dl className="tour-facts tour-results">
        <div><dt>Order</dt><dd>1 created</dd></div>
        <div><dt>HubSpot update</dt><dd>{crm}</dd></div>
        <div><dt>Slack notification</dt><dd>{slack}</dd></div>
        {run.rateLimited && <div><dt>Retry</dt><dd>Rate limited once · retry succeeded</dd></div>}
        {run.duplicate && <div><dt>Duplicate delivery</dt><dd>Recognized · existing order reused</dd></div>}
      </dl>
      <details className="tour-details">
        <summary>Timeline and run identifiers</summary>
        <dl className="tour-identifiers">
          <div><dt>Payment ID</dt><dd><code>{paymentId(run)}</code></dd></div>
          <div><dt>Order ID</dt><dd><code>ORD-{runLabel(run)}</code></dd></div>
        </dl>
        <ol className="tour-timeline">{run.timeline.map((entry) => <li key={entry}>{entry}</li>)}</ol>
      </details>
    </>
  )
}

function ReceiptEvidence() {
  return (
    <section className="tour-backend" aria-labelledby="receipt-backend-title">
      <h2 id="receipt-backend-title">How the backend handles this</h2>
      <ul>
        <li><strong>Duplicate payments.</strong> PostgreSQL keeps one order per payment per tenant. A replay returns the existing run. <a href={evidence.duplicate}>See the measured replay test</a>.</li>
        <li><strong>Approval gate.</strong> The worker applies the approved HubSpot change before it sends the Slack notification.</li>
        <li><strong>Rate limits.</strong> The worker schedules a retry for transient connector errors and honors the provider’s retry delay within the retry policy. <a href={evidence.workflow}>See workflow verification</a>.</li>
      </ul>
      <a href={evidence.sandbox}>Read the redacted Mac sandbox receipt</a>
    </section>
  )
}

export function FactoryExperience({ onExit }: { onExit: () => void }) {
  const [run, dispatch] = useReducer(simulate, 1, createRun)
  const [reviewing, setReviewing] = useState<number | null>(null)
  const current = reviewing ?? run.stage
  const station = stations[current]
  const heading = useRef<HTMLHeadingElement>(null)
  const complete = run.stage === receiptStep
  const status = complete ? 'Complete' : run.decision === 'pending' ? 'Awaiting approval' : run.decision === 'rejected' ? 'CRM update rejected' : 'CRM update approved'

  useLayoutEffect(() => {
    heading.current?.focus()
  }, [current, run.number])

  function restart() {
    setReviewing(null)
    dispatch({ type: 'restart' })
  }

  return (
    <main className="factory-workspace" id="sample-workflow">
      <header className="tour-cap">
        <span className="tour-brand"><img src={`${import.meta.env.BASE_URL}integratex-icon.svg`} width={24} height={24} alt="" /> Integrate<b>X</b> <span>Data Factory</span></span>
        <div className="tour-actions">
          <span className="tour-mode">Simulated workflow</span>
          <button className="tour-link-button" onClick={onExit} aria-describedby="entrance-help">Entrance</button>
          <span id="entrance-help" hidden>Return to the entrance and clear this sample run.</span>
        </div>
      </header>

      <div className="tour-frame">
        <nav aria-label="Factory stations">
          <ol className="tour-stations">
            {stations.map(({ label, icon: Icon }, index) => (
              <li key={label}>
                <button
                  aria-current={index === current ? 'step' : undefined}
                  disabled={index > run.stage && index !== receiptStep}
                  onClick={() => setReviewing(index === run.stage ? null : index)}
                >
                  <Icon size={18} aria-hidden="true" />
                  <span>{label}</span>
                </button>
              </li>
            ))}
          </ol>
        </nav>

        <section className="tour-ticket" aria-labelledby="station-title">
          <div className="tour-ticket-header">
            <span>Step {current + 1} of {stations.length} · Run {runLabel(run)}</span>
            <span className="tour-ticket-status">{status}</span>
          </div>
          <h1 id="station-title" ref={heading} tabIndex={-1}>{station.title}</h1>

          {current === 0 && <>
            <p>The sample payment created one PostgreSQL order. The HubSpot update and Slack notification require approval.</p>
            <dl className="tour-facts">
              <div><dt>Stripe test payment</dt><dd>{sample.amount} <small>· {paymentId(run)}</small></dd></div>
              <div><dt>Order</dt><dd>1 created <small>· ORD-{runLabel(run)}</small></dd></div>
              <div><dt>HubSpot update</dt><dd>{run.decision === 'pending' ? 'Pending approval' : run.decision === 'approved' ? 'Approved' : 'Rejected'}</dd></div>
            </dl>
            {reviewing === null && <button className="tour-primary" onClick={() => dispatch({ type: 'advance', from: 0 })}>Review the workflow</button>}
          </>}

          {current === 1 && <>
            <p>One payment starts one run. The HubSpot change needs approval before the Slack notification can be sent.</p>
            <ol className="tour-route">
              <li>Stripe payment</li><li>PostgreSQL order</li><li>HubSpot approval</li><li>Slack notification</li><li>Execution receipt</li>
            </ol>
            <details className="tour-details">
              <summary>API documentation and technical details</summary>
              <ol className="tour-timeline">
                <li><strong>Store the work.</strong> The API saves the signed delivery, workflow, and outbox entry in one PostgreSQL transaction.</li>
                <li><strong>Dispatch the work.</strong> The dispatcher reads the saved outbox and passes jobs through Redis to a worker.</li>
                <li><strong>Record the outcome.</strong> The worker creates one order, waits for the decision, and records each connector attempt in the receipt.</li>
              </ol>
              <p>This tour uses sample data in your browser. <a href={evidence.runtime}>Inspect the managed runtime</a>.</p>
              <ul>
                <li><a href="https://docs.stripe.com/webhooks">Stripe webhooks</a></li>
                <li><a href="https://developers.hubspot.com/docs/api-reference/crm-contacts-v3/guide">HubSpot Contacts API</a></li>
                <li><a href="https://docs.slack.dev/reference/methods/chat.postMessage/">Slack message API</a></li>
              </ul>
            </details>
            {reviewing === null && <button className="tour-primary" onClick={() => dispatch({ type: 'advance', from: 1 })}>Review the CRM update</button>}
          </>}

          {current === 2 && <>
            <p>IntegrateX proposes changing one HubSpot field on the sample contact <strong>{sample.contact}</strong>.</p>
            <dl className="tour-facts tour-proposal">
              <div><dt>Field</dt><dd>{sample.field}</dd></div>
              <div><dt>Current value</dt><dd>{sample.before}</dd></div>
              <div><dt>Proposed value</dt><dd><code>{paymentId(run)}</code></dd></div>
            </dl>
            {reviewing === null ? <>
              <p>Approval allows the HubSpot change and a Slack notification. Rejection skips both and keeps the order.</p>
              <div className="tour-actions">
                <button className="tour-primary" onClick={() => dispatch({ type: 'decide', decision: 'approved' })}>Approve CRM update</button>
                <button className="tour-secondary" onClick={() => dispatch({ type: 'decide', decision: 'rejected' })}>Reject update</button>
              </div>
            </> : <p>Decision recorded as <strong>{run.decision}</strong>.</p>}
          </>}

          {current === 3 && <>
            <p>{run.decision === 'approved'
              ? 'You approved the HubSpot change. Try a temporary failure, send the same payment again, or finish the run as is.'
              : 'You rejected the HubSpot change. The order stays in place, and HubSpot and Slack are skipped. You can still resend the payment.'}</p>
            {reviewing === null && <>
              <div className="tour-lab">
                {run.decision === 'approved' && <div>
                  <button className="tour-secondary" aria-disabled={run.rateLimited} onClick={() => dispatch({ type: 'rate-limit' })}>Simulate a rate limit</button>
                  <div className="tour-lab-feedback" role="status">
                    {run.rateLimited ? <>
                      <p><strong>Attempt 1:</strong> Rate limited (HTTP 429)</p>
                      <p><strong>Attempt 2:</strong> Retry succeeded. HubSpot is updated in this sample.</p>
                      <p>Slack is sent when you finish the run.</p>
                    </> : <p>Give the first HubSpot attempt a temporary error (HTTP 429). IntegrateX will retry it.</p>}
                  </div>
                </div>}
                <div>
                  <button className="tour-secondary" aria-disabled={run.duplicate} onClick={() => dispatch({ type: 'resend' })}>Resend this payment</button>
                  <p role="status">{run.duplicate ? 'Duplicate recognized. This run still has one order.' : 'Deliver the same payment again to reuse the original run and order.'}</p>
                </div>
              </div>
              <button className="tour-primary" onClick={() => dispatch({ type: 'finish' })}>Finish run and view receipt</button>
            </>}
          </>}

          {current === receiptStep && <>
            <p>{complete ? 'This receipt records the choices and results from your sample run.' : 'This run is still in progress. The receipt shows what has happened so far.'}</p>
            <Receipt run={run} />
            {complete && <button className="tour-primary" onClick={restart}>Start over</button>}
          </>}

          {reviewing !== null && <button className="tour-primary" onClick={() => setReviewing(null)}>
            {complete ? 'Back to receipt' : `Continue to ${stations[run.stage].label.toLowerCase()}`}
          </button>}

          {current === receiptStep && <>
            <div className="tour-utilities"><a className="tour-text-link" href="#engineering-evidence">View engineering evidence</a></div>
            <ReceiptEvidence />
          </>}

          {current !== receiptStep && reviewing === null && <div className="tour-utilities">
            <button className="tour-link-button" onClick={() => setReviewing(receiptStep)}>Check run so far</button>
            <button className="tour-link-button" onClick={restart}>Start over</button>
          </div>}
        </section>
      </div>
    </main>
  )
}

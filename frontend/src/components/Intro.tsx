import { ArrowDown, Box, ScanLine } from 'lucide-react'

export function Intro({ onEnter }: { onEnter: () => void }) {
  return (
    <main className="factory-intro">
      <header className="factory-intro-head">
        <span><img src={`${import.meta.env.BASE_URL}integratex-icon.svg`} width={24} height={24} alt="" /> IntegrateX Data Factory</span>
        {import.meta.env.VITE_RUNTIME_UI === 'true' && <a href="?runtime">Open authenticated runtime</a>}
      </header>

      <div className="intro-floor">
        <div className="intro-manifest">
          <p className="intro-tagline">Messy requests go in.</p>
          <h1>One payment. One order. <em>Every decision recorded.</em></h1>
          <p className="intro-summary">Follow a Stripe test payment as IntegrateX creates a PostgreSQL order, asks before updating HubSpot, and records the outcome.</p>
          <div className="intro-start">
            <span>Simulated data · No login</span>
            <div className="tour-actions">
              <button className="tour-primary" onClick={onEnter}>Run the sample workflow</button>
              <a className="tour-text-link" href="#engineering-evidence">View engineering evidence <ArrowDown size={16} aria-hidden="true" /></a>
            </div>
          </div>
          <a className="intro-proof" href="#engineering-evidence">
            <small>Local benchmark · Connector stubs</small>
            <strong>1,000 test deliveries → 100 PostgreSQL orders</strong>
          </a>
        </div>

        <div className="intro-machine" aria-hidden="true">
          <div className="machine-roof"><i /><i /><i /></div>
          <div className="machine-wheel wheel-one"><span /><span /><span /><span /><span /><span /></div>
          <div className="machine-wheel wheel-two"><span /><span /><span /><span /><span /><span /></div>
          <div className="machine-screen"><ScanLine size={24} /><strong>Proof engine</strong></div>
          <div className="machine-slot"><Box size={20} /><i /></div>
          <div className="machine-legs"><i /><i /></div>
        </div>
      </div>
    </main>
  )
}

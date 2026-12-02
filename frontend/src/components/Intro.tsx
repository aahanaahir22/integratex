import { ArrowDown, Asterisk, Box, ScanLine } from 'lucide-react'
import { motion, useReducedMotion } from 'framer-motion'

const beltWords = ['PAYMENT', 'ORDER', 'APPROVAL', 'RECOVERY', 'RECEIPT']

export function Intro({ onEnter }: { onEnter: () => void }) {
  const quiet = useReducedMotion()

  return (
    <main className="factory-intro">
      <div className="intro-safety-stripe" aria-hidden="true" />
      <header className="factory-intro-head">
        <span><img src={`${import.meta.env.BASE_URL}integratex-icon.svg`} width={24} height={24} alt="" /> IntegrateX Data Factory</span>
        {import.meta.env.VITE_RUNTIME_UI === 'true' && <a href="?runtime">Open authenticated runtime</a>}
      </header>

      <div className="intro-wordmark" aria-hidden="true">
        <span>INTEGRATE</span><b>X</b>
      </div>

      <div className="intro-floor">
        <div className="intro-manifest">
          <h1>Messy requests <em>go in.</em></h1>
          <p>Follow a Stripe test payment as IntegrateX creates one order, asks before updating HubSpot, and records what happened.</p>
          <div className="intro-start">
            <span>Simulated data · No login</span>
            <button className="tour-primary" onClick={onEnter}>Run the sample workflow</button>
            <a className="tour-text-link" href="#engineering-evidence">View engineering evidence <ArrowDown size={16} aria-hidden="true" /></a>
          </div>
        </div>

        <div className="intro-machine" aria-hidden="true">
          <div className="machine-roof"><i /><i /><i /></div>
          <motion.div className="machine-wheel wheel-one" animate={quiet ? undefined : { rotate: 360 }} transition={{ duration: 8, repeat: Infinity, ease: 'linear' }}><span /><span /><span /><span /><span /><span /></motion.div>
          <motion.div className="machine-wheel wheel-two" animate={quiet ? undefined : { rotate: -360 }} transition={{ duration: 5, repeat: Infinity, ease: 'linear' }}><span /><span /><span /><span /><span /><span /></motion.div>
          <div className="machine-screen"><ScanLine size={28} /><strong>PROOF<br />ENGINE</strong><small>VALIDATING…</small></div>
          <div className="machine-slot"><Box size={22} /><motion.i animate={quiet ? undefined : { x: [0, 148, 148], opacity: [1, 1, 0] }} transition={{ duration: 3, repeat: Infinity, times: [0, .78, 1] }} /></div>
          <div className="machine-legs"><i /><i /></div>
        </div>
      </div>

      <div className="intro-conveyor" aria-hidden="true">
        <motion.div animate={quiet ? undefined : { x: ['0%', '-50%'] }} transition={{ duration: 18, repeat: Infinity, ease: 'linear' }}>
          {[0, 1].map((set) => <span key={set}>{beltWords.map((word) => <b key={word}><Asterisk size={13} /> {word}</b>)}</span>)}
        </motion.div>
      </div>
    </main>
  )
}

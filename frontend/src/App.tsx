import { useState } from 'react'
import { MotionConfig } from 'framer-motion'
import { EngineeringEvidence } from './components/EngineeringEvidence'
import { FactoryExperience } from './components/FactoryExperience'
import { Intro } from './components/Intro'
import { RuntimeConsole } from './components/RuntimeConsole'

function PublicDemo() {
  const [entered, setEntered] = useState(false)

  return (
    <div className="data-factory-shell">
      {entered ? <FactoryExperience /> : <Intro onEnter={() => setEntered(true)} />}
      <EngineeringEvidence />
    </div>
  )
}

export default function App() {
  const runtime = import.meta.env.VITE_RUNTIME_UI === 'true' && new URLSearchParams(window.location.search).has('runtime')
  return <MotionConfig reducedMotion="user">{runtime ? <RuntimeConsole /> : <PublicDemo />}</MotionConfig>
}

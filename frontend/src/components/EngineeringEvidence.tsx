import { evidence } from '../evidence'

export function EngineeringEvidence() {
  return (
    <section className="engineering-evidence" id="engineering-evidence" aria-labelledby="evidence-title" tabIndex={-1}>
      <div className="engineering-inner">
        <h2 id="evidence-title">Engineering evidence</h2>
        <p>Local backend benchmarks used controlled connector stubs.</p>
        <ul className="engineering-results">
          <li>
            <strong>100 PostgreSQL orders</strong>
            <span>From 1,000 test deliveries for 100 payments.</span>
            <a href={evidence.duplicate}>Duplicate-delivery results</a>
          </li>
          <li>
            <strong>24,000 signed test requests</strong>
            <span>Acknowledged over 10 minutes at a target of 40 events/sec, with zero HTTP errors and 222.7 ms p95 webhook acknowledgment latency.</span>
            <a href={evidence.benchmark}>Benchmark report</a>
          </li>
        </ul>
        <ul className="engineering-links">
          <li><a href={evidence.rawData}>Raw benchmark data</a></li>
          <li><a href={evidence.workflow}>Passing workflow verification</a></li>
          <li><a href={evidence.architecture}>Architecture case study</a></li>
          <li><a href={evidence.walkthrough}>90-second walkthrough</a></li>
        </ul>
        <article className="engineering-sandbox">
          <h3>Provider sandbox run</h3>
          <p>A Stripe sandbox payment created one order on Mac staging, then an authenticated approval led to a verified HubSpot test-field update and one matching Slack notification.</p>
          <a href={evidence.sandbox}>Read the redacted Mac sandbox receipt</a>
        </article>
      </div>
    </section>
  )
}

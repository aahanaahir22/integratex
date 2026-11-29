const repository = 'https://github.com/aahanaahir22/integratex'
// Keep these links pinned to the published scaling evidence from PR #20.
const evidenceCommit = 'ebaa5b619b50c0ee8ca66b14a3b22a86b0f4d5bf'

export function EngineeringEvidence() {
  return (
    <section className="engineering-evidence" id="engineering-evidence" aria-labelledby="evidence-title" tabIndex={-1}>
      <div className="engineering-inner">
        <h2 id="evidence-title">Engineering evidence</h2>
        <p>Local benchmarks ran the backend with controlled connector stubs.</p>
        <ul className="engineering-results">
          <li><strong>100 PostgreSQL orders</strong><span>from 1,000 test deliveries for 100 payments.</span></li>
          <li><strong>24,000 signed test requests</strong><span>acknowledged at 40 events/sec for 10 minutes, with zero HTTP errors and 222.7 ms p95 acknowledgment latency.</span></li>
        </ul>
        <ul className="engineering-links">
          <li><a href={`${repository}/blob/${evidenceCommit}/docs/SCALING.md`}>Benchmark report</a></li>
          <li><a href={`${repository}/tree/${evidenceCommit}/docs/benchmarks/scaling`}>Raw benchmark data</a></li>
          <li><a href={`${repository}/actions/runs/46274961055`}>Passing workflow verification</a></li>
          <li><a href={`${repository}/blob/${evidenceCommit}/docs/CASE_STUDY.md`}>Architecture case study</a></li>
        </ul>
      </div>
    </section>
  )
}

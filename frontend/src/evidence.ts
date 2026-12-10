const repository = 'https://github.com/aahanaahir22/integratex'
const scalingRevision = 'ebaa5b619b50c0ee8ca66b14a3b22a86b0f4d5bf'
const sandboxRevision = '9760b8b799e1f9e7be28925e1e3ac2a079e65875'

export const evidence = {
  benchmark: `${repository}/blob/${scalingRevision}/docs/SCALING.md`,
  duplicate: `${repository}/blob/${scalingRevision}/docs/SCALING.md#reliability-rerun`,
  runtime: `${repository}/blob/main/docs/MANAGED_RUNTIME.md`,
  walkthrough: `${repository}/blob/main/docs/RECRUITER_DEMO.md`,
  rawData: `${repository}/tree/${scalingRevision}/docs/benchmarks/scaling`,
  workflow: `${repository}/actions/runs/46274961055`,
  architecture: `${repository}/blob/${scalingRevision}/docs/CASE_STUDY.md`,
  sandbox: `${repository}/blob/${sandboxRevision}/docs/STAGING_VERIFICATION.md#mac-staging-provider-receipt`,
}

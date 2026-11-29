# 90-second IntegrateX walkthrough

Set up a disposable runtime using the [managed runtime guide](MANAGED_RUNTIME.md). Generate a signed test event and a short-lived development access token. Keep the token entry off screen. For the failure segment use the local stub mode and enable the test controls.

| Time | Show | Say |
|---|---|---|
| 0–12 s | Open the public Data Factory entrance. Switch to the authenticated runtime. | “IntegrateX turns a Stripe payment into an order, an approved CRM update, and a Slack notification. The public tour is a simulation. This is the local execution console.” |
| 12–27 s | Send the signed Stripe fixture. Select the pending run. | “FastAPI verifies the signed event. PostgreSQL records it and an outbox entry in the same transaction. A Celery worker creates the order.” |
| 27–43 s | Open the Human Guard. Show the contact, field, and proposed new value. | “The run pauses here. A reviewer sees exactly what will change. Approval is tied to this execution and recorded with the decision.” |
| 43–60 s | Schedule a test 429, approve, and show the retry in the Failure Lab. | “This run is using a controlled connector. The first CRM attempt receives a rate limit. The worker waits for the retry policy and then finishes the step.” |
| 60–76 s | Send the identical test fixture. Show the duplicate response and the same run ID. | “Replaying the same event returns the original run. The measured benchmark sent 1,000 deliveries for 100 payments and found 100 orders in PostgreSQL.” |
| 76–90 s | Open the completed execution receipt and benchmark report. | “This receipt reflects the actual worker attempts, the recorded decision, and the final result. The benchmark report contains the raw measurements and their environment.” |

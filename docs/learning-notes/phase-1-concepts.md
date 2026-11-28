# Phase 1: Concepts & Knowledge Check

## IAM is part of your AI safety design
For an agent, the question is "what can the model do if it is completely fooled?" A prompt injection hidden in a manual or an NHTSA summary might persuade the model to call `add_maintenance_record` with attacker-chosen values. Our answer is enforced in IAM, not in prompts:

```
model → write tool → write_proposals Lambda ──(IAM: PutItem PendingActions only)──▶ proposal
                                                    ✗ cannot touch records/vehicles
human click → Streamlit server → action_executor ──(IAM: the only data writer)──▶ DynamoDB
```
The worst case is a visible, unconfirmed proposal that expires via TTL.

## Access-pattern-first data modelling
In DynamoDB you design keys for the queries you will run, not for the entities. Two tricks in this phase:
- **Composite sort key** `service_date#maintenance_id`: lexicographic order equals chronological order, so "history newest first" is a single `Query` with `ScanIndexForward=false`.
- **Sparse GSI**: only items that *have* `open_due_date` appear in the index. "Upcoming reminders" reads only open reminders by design.

## Why structured data does not go into the vector store
Embeddings answer "what text is *semantically similar*?" Maintenance questions need "what is *exactly* the last oil change?" and "what is the *exact* sum of costs?" Vector search is approximate (ANN), has no transactions, and returns similar rather than equal. Store facts in DynamoDB and prose in the vector index.

## Plans are the review artefact
`terraform plan` is the contract you approve. We saved both plans (redacted) in `docs/architecture/plans/`. Apply always uses a *saved* plan file (`make dev-apply` applies `tfplan`), so what you reviewed is exactly what runs.

## Knowledge check
1. The `write_proposals` role can `PutItem` on `pending-actions`. Why does it also need `GetItem` on `vehicles`, and what attack would succeed without that check *in the Lambda code*, even with correct IAM?
2. A reminder's status changes from OPEN to DONE. What exact DynamoDB update keeps the `open-by-due-date` index correct, and why does it cost nothing to "filter out" done reminders?
3. Why can't we pre-create the AgentCore Runtime log group the way we pre-create Lambda log groups, and how is the Runtime role's log permission still scoped?
4. The budget is $25 and alerts at 100% forecasted. Name two reasons you could still be billed more than $25 in a month.
5. Why does the bootstrap configuration use local state, and what is the recovery path if its local state file is lost?

# Independent Review Live Test v3

Status: frozen for reviewer-only recovery execution.

## Decision

- Decision ID: `DEC-independent-review-live-v3`
- Parent authority: `DEC-independent-review-live-v2`
- Source merge, push, release activation, and destructive cleanup: operator only

This test does not retry the failed v2 implementation provider invocation. The
operator materializes the retained candidate in a new isolated target commit
after focused inspection. The built-in deterministic fake runtime creates a small marker,
causing the controller to integrate the exact candidate baseline and run its
focused verification. One real reviewer then evaluates that integrated state.

## Question

With an explicit decision binding and a valid controller-owned code state, can
the repaired runtime independently dispatch a reviewer, accept a read-only
structured recommendation, and persist its artifact and decision?

## Execution

- Taskpack: `independent-review-live-v3`
- Stage 1: built-in deterministic fake worker; no model invocation
- Stage 2: one `reviewer` Codex invocation
- Reviewer route: `gpt-5.6-terra`, medium reasoning
- Maximum inflight attempts: `1`
- Maximum attempts per task: `1`
- Reviewer timeout: `1,200` seconds
- Retries and follow-up rounds: forbidden
- Provider invocation limit: `1`
- Settled token observation boundary: `1,500,000` tokens

The run process prepends a test-only Codex wrapper that injects
`--output-schema` with a strict role-specific schema. The taskpack itself does
not gain an arbitrary command surface. This tests the available provider
mechanism without yet changing the global adapter contract for every AgentTeam
role.

## Authority And Lineage

The taskpack embeds `taskpack_decision_contract.v1` and binds both tasks to
`DEC-independent-review-live-v3`. The deterministic stage must integrate one
marker patch and pass the two focused status tests. The controller must then
publish an acceptance decision and exact integration code-state reference. The
reviewer must echo those values from its dispatch contract.

## Acceptance

The run passes only when:

1. no implementation model is called;
2. the deterministic marker is integrated and focused controller verification
   passes against the isolated candidate commit;
3. exactly one reviewer provider invocation is recorded;
4. the reviewer changes no repository files;
5. the retained recommendation identifies the staged task, attempt, integrated
   commit, and controller verification exactly;
6. a review artifact and decision-ledger record are persisted;
7. the candidate `agentteam status` output exposes the retained review;
8. token usage is complete and attributable to the reviewer role;
9. the source branch remains unchanged until operator review and full tests.

Provider failure, schema rejection, invalid lineage, source modification, or a
token-boundary overrun is a valid failed result. No run state may be manually
edited to produce success.

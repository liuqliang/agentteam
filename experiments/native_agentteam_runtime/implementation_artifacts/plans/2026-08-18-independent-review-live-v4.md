# Independent Review Live Test v4

Status: completed; the reviewer accepted the exact integrated candidate.

## Decision

- Decision ID: `DEC-independent-review-live-v4`
- Predecessor: `DEC-independent-review-live-v3`
- Candidate implementation commit: `9772c2bd25cb556325d214c4ed798c23254495e9`
- Source merge, push, release activation, and destructive cleanup: operator only

Repeat the v3 reviewer-only recovery with the schema correction evidenced by
the v3 API error. The deterministic fake worker and controller verification
remain unchanged. The reviewer schema now declares both `type` and `const` for
constant string fields.

## Execution And Acceptance

- one deterministic fake staging task;
- one real `reviewer` task using `gpt-5.6-terra` medium;
- one attempt per task, no retries or follow-up;
- one provider invocation maximum;
- `1,500,000` settled-token observation boundary;
- explicit `taskpack_decision_contract.v1` binding for both tasks;
- exact integration code state and focused controller verification required;
- reviewer must remain read-only and emit a valid
  `independent_semantic_review.v1` result;
- review artifact, decision record, recommendation status projection, and
  attributable token usage must all be retained;
- no source merge before operator review and complete provider-free tests.

Any provider, schema, identity, lineage, verification, or persistence failure
remains a failed result. Run state must not be edited after execution.

## Recorded Outcome

The corrected-schema run completed without retries. The independent reviewer
accepted integration code state `22ca14157731f7e387160a16fd16f8f0eee733ac`,
and the runtime retained both review record `REV-a7575b129b416323273fb474`
and decision `DEC-review-a7575b129b416323273fb474`. See
`implementation_artifacts/reports/2026-08-18-independent-review-live-v4-result.md`
for the verification and provider-usage evidence.

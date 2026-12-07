# Requests Full Taskpack Validation Review

## Decision

The execution mechanism passed this validation, but the Requests candidate did
not. The runtime completed parallel implementation, serial integration,
task-specific controller verification, milestone review, final verification,
and complete token accounting. Neither candidate resolved the frozen official
evaluator, so no target merge is authorized.

## Findings

### P0: Internal completion did not establish benchmark correctness

Run v3 completed three implementation tasks and two independent reviews with
zero blockers. Its combined patch also passed the frozen public-contract
checks. The official evaluator nevertheless reported only `1/2` fix-to-pass
and `127/136` pass-to-pass. Run v4's bounded repair also completed and passed
its revised public verifier, but the official result was `0/2` and `94/136`.
Both candidates remain rejected.

### P1: The execution taskpack drifted from its planning authority

The accepted planning artifact deliberately left the exact `security` extra
dependency set to repository-grounded implementation and required a stop when
that contract could not be derived. The manually authored v1-v3 taskpack added
an unsupported criterion that the extra contain Certifi. That changed an open
semantic question into false authority. The worker and reviewer then behaved
consistently with the wrong contract.

The v4 repair used the bundled urllib3 PyOpenSSL module as repository evidence
for `pyOpenSSL`, `ndg-httpsclient`, and `pyasn1`. This is a reasonable public
contract interpretation, but the aggregate official score did not validate it.
Further hidden-test-guided guessing is not authorized.

### P1: Integration verification had the wrong lifecycle scope

The initial frozen verifier required all release features after every isolated
task patch. Valid task patches were applied and then rejected because sibling
tasks had not integrated yet. A delta-aware integration verifier fixed the
runtime path; the strict release verifier ran only after the combined baseline
was complete. This distinction needs a native taskpack contract rather than an
operator-authored script convention.

### P1: Retry classification trusted log text over explicit errors

`invalid_output_last_message_json` should escalate the model, but incidental
transient words in the full stdout changed the decision to same-model retry.
The runtime now gives explicit model-output and environment error codes
precedence over free-form heuristics, with a regression covering contaminated
stdout.

### P2: Failed attempts dominated cost

The v2 misconfigured run consumed `2,666,009` tokens and produced no accepted
integration. The corrected v3 path plus the v4 repair consumed `1,450,599`
tokens. Across all model-bearing attempts, this validation used `4,116,608`
tokens: `4,049,845` input and `66,763` output. Avoiding lifecycle-level false
retries is therefore a first-order cost control, not only a correctness fix.

### P2: Aggregate evaluator feedback is insufficient for automatic repair

The evaluator intentionally returned aggregate scoring without exposing gold
tests to workers. That preserves experiment isolation, but `F2P/P2P` counts
alone cannot identify a safe next code change. A long-running framework needs
a bounded, gold-safe failure classification or must stop for operator review;
it must not repeatedly tune task semantics against hidden aggregate scores.

## What Worked

- Three implementation workers operated on isolated worktrees from one source
  commit and integrated into one baseline without losing sibling changes.
- L2 repository handoff, role routing, controller verification additions, and
  milestone reviewers all executed.
- Provider usage was available for all 13 model invocations across retained
  model-bearing runs.
- The target source checkout stayed unmerged and unpushed.

## Required Follow-up

1. Represent `task_delta` and `final_candidate` verification as separate
   first-class taskpack stages.
2. Validate generated taskpacks against their semantic planning authority and
   reject newly invented acceptance criteria.
3. Preserve unresolved semantic gaps as stop conditions instead of silently
   converting them into implementation requirements.
4. Add strict structured output for implementation workers or bounded parsing
   recovery so a one-character JSON error cannot discard a valid patch.
5. Define gold-safe evaluator failure categories before enabling automatic
   benchmark repair loops.

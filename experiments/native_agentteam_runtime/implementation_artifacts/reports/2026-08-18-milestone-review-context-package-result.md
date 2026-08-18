# Milestone Review Context Package Result

Status: implementation passed; live mechanism validated with experiment limits.

## Result

AgentTeam now builds one deterministic, bounded context package before an
`independent_semantic_review.v2` milestone review. The package is bound to the
final integration commit and its own SHA-256 digest, and contains reviewed task
lineage, changed-file metadata and excerpts, controller verification evidence,
decision references, and artifact locators. Git, the frozen taskpack, and
controller verification remain the authority sources.

The mailbox validates the package before provider launch. Codex reviewers read
the package first and receive a controller-generated output schema, preventing
the object-shaped `evidence_references` that invalidated earlier live reviews.
Status and final reports retain package size, reviewed file/task counts, review
decision lineage, and per-role/per-invocation token and wall-time usage.

Operator review added two corrections before integration:

- milestone dependencies are ordered against the actual integration HEAD, not
  step insertion order, so parallel completion cannot select a stale final
  code state;
- a validated and retained independent-review artifact is complete reviewer
  evidence, so an L2 review no longer reports a contradictory missing generic
  `evidence_summary`.

## Live Runs

| Run | Reviewer calls | Reviewer tokens | Outcome |
| --- | ---: | ---: | --- |
| task-review control | 3 | 870,198 | Two accepted; one semantically accepted but rejected for object-shaped evidence references |
| milestone `v3` | 1 | 1,417,138 | Invalid treatment: it used the installed pre-feature runtime and generated no context package |
| milestone `v4` | 1 | 447,601 | Real package path used; semantic result was `accept`, but the same output-shape error blocked retention |
| milestone `v5` | 1 | 390,931 | Accepted with complete 1/1 invocation usage coverage and retained context evidence |

The `v5` package was `8,652` bytes and reported one changed file, three reviewed
tasks, and three controller-verification records. The Reviewer used 385,997
input, 328,704 cached input, 4,934 output, and 1,165 reasoning tokens over 117
seconds. Its recommendation was `accept`, with no unresolved items.

## Interpretation Limit

These runs prove the runtime mechanism, strict Reviewer output, retained usage,
and one-review milestone route. They do not establish a causal token-saving
result for a real L2 implementation.

The control created the implementation through three real workers, while the
milestone treatment replayed three deterministic staging tasks from a repository
that already contained the candidate. Consequently, the generated `v5` diff
contained only the final acceptance marker rather than the complete source
change. The observed reduction from 870,198 task-review tokens to 390,931
milestone-review tokens is therefore descriptive only. A later paired run must
start both arms from the same pre-change commit and integrate the same real
source patches before comparing review quality and cost.

## Verification

- focused review-context, reporting, and independent-review tests: `28` passed;
- complete runtime discovery: `1,301` tests passed, `7` skipped in `186.625s`;
- live `v5`: one real Reviewer invocation, recommendation retained as `accept`;
- Python compilation and `git diff --check`: passed;
- stale package, digest mismatch, parallel result ordering, v1 compatibility,
  strict output schema, and Reviewer evidence projection have regression tests.

Source push and release activation were not performed.

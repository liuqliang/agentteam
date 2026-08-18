# Milestone Review Context Package

Status: operator-approved L2 implementation and paired live validation contract.

## Decision

- Decision ID: `DEC-milestone-review-context-package-v1`
- Authority: operator implementation direction
- Risk: `L2`
- Source merge, push, and release activation: forbidden during the experiment

Implement a compact, controller-built context package for one aggregate
milestone reviewer. The package is navigation and evidence input, not a new
authority source. Git remains code-state authority, the taskpack remains scope
authority, controller verification remains mechanical evidence, and the
reviewer's retained recommendation remains semantic review evidence.

The first implementation run also validates the newly implemented review
routing. Two frozen taskpacks must start from the same repository commit and
carry the same implementation objectives, models, verification command, and
write scopes. The control uses task-shaped review after every implementation
task. The treatment uses one review after the integrated milestone.

## Required Capability

Before dispatching an `independent_semantic_review.v2` reviewer, the controller
must construct a bounded review context that identifies:

- the milestone and reviewed task and attempt lineage;
- the base and final integration commits;
- task objectives, acceptance criteria, and declared scopes;
- changed files and bounded diff statistics or excerpts;
- controller verification commands and outcomes;
- decision and unresolved-item references when available;
- content digests and artifact pointers needed to detect stale input.

The package must not copy the full repository or full source files. The
reviewer may inspect referenced changed files when semantic judgment requires
it. A package whose final code-state binding differs from the dispatch
contract must fail closed before provider launch.

## L2 Task Graph

All implementation tasks belong to milestone `MILESTONE-REVIEW-CONTEXT-V1`.

1. `TASK-REVIEW-CONTEXT-BUILDER`
   - Define the versioned package and deterministic builder.
   - Add boundedness, canonicalization, digest, and stale-binding tests.
2. `TASK-REVIEW-CONTEXT-RUNTIME`
   - Build the package from final integrated milestone state.
   - Attach its path, digest, and code-state binding to reviewer dispatch.
   - Render a reviewer-specific prompt that starts from the package and only
     opens source files as needed.
3. `TASK-REVIEW-CONTEXT-REPORTING`
   - Expose package size, reviewed file count, reviewer invocation count, and
     reviewer token usage through retained status/report evidence.
   - Preserve `independent_semantic_review.v1`, explicit task mode, and
     historical taskpack behavior.

The task-review control inserts one independent reviewer after each task. The
milestone treatment has one reviewer depending directly on all three tasks.

## Frozen Verification

The controller runs:

```text
python3 -m unittest discover -s experiments/native_agentteam_runtime/m0_runtime/tests -p test*.py
```

Workers may add focused commands, but they may not replace or weaken the frozen
command. The operator will also run Python compilation and `git diff --check`
before accepting a candidate.

## Acceptance

Implementation acceptance requires:

1. deterministic output for identical inputs;
2. explicit schema version, final integration commit, and SHA-256 binding;
3. rejection of stale or mismatched review context before provider launch;
4. bounded metadata and excerpts rather than source-file duplication;
5. one aggregate context for `independent_semantic_review.v2`;
6. no behavior regression for v1 or explicit task review;
7. complete provider-usage attribution for every live worker and reviewer;
8. the frozen full test suite passes in the final integration candidate.

## Paired Validation

The paired run records, by role and invocation:

- total, input, cached input, uncached input, output, and reasoning tokens;
- invocation count and provider wall time;
- review recommendation and unresolved items;
- changed files, final integration commit, and verification outcome;
- context-package bytes and reviewed-file count when available.

This first pair is a mechanism check. It may establish that milestone routing
uses fewer reviewer invocations and fewer reviewer tokens for this task. It is
not enough to claim general benchmark superiority. Repetition is considered
only after both runs preserve implementation quality and complete usage
coverage.

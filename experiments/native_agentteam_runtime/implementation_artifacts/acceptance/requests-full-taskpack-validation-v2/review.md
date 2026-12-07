# Requests v2 Long-Task Validation Review

## Decision

The v2 AgentTeam workflow demonstrated the intended long-task execution
mechanics, but the Requests candidate is rejected. The combined candidate
passed all frozen public checks and the recovery reviewer accepted the current
run's security delta. The official evaluator still reported only `1/2` F2P and
`129/136` P2P, so no merge into the target source is authorized.

## What Worked

- A semantic preflight isolated the unresolved security-extra dependency set
  before implementation, and an operator decision resolved that gap without
  exposing benchmark gold.
- A repo-map worker produced a reusable handoff before three L2 implementation
  workers ran in isolated worktrees.
- The protocol and redirect workers ran concurrently, then integrated serially
  into one baseline with focused controller verification.
- A recovery taskpack reused the prior integration commit and repo-map handoff
  instead of rerunning the already accepted implementation tasks.
- The final controller command checked the four public requirements exactly
  once on the complete candidate.
- Provider-reported token usage was retained for all 11 model invocations.

## Findings

### P0: Public completion still did not establish benchmark correctness

The public verifier passed the security-extra metadata, Certifi behavior,
`ProtocolError` mapping, redirect-cycle termination, and diff hygiene. The
official evaluator still failed one of two fix-to-pass tests and seven of 136
pass-to-pass tests. Aggregate hidden scores are not sufficient authority for a
safe repair, so the workflow stops rather than tuning against hidden outcomes.

### P1: Cross-run recovery review did not cover inherited code

The recovery reviewer saw the current run's `setup.py` delta and accepted it.
The review context reported one reviewed file and one reviewed task; it did not
include the adapter and redirect changes inherited from the previous run's
integration baseline. Final deterministic verification covered those changes,
but the claimed complete milestone semantic review did not occur. Recovery
review contexts need an explicit original-base-to-recovery-head delta or a
chain of previously accepted review decisions.

### P1: Reporting-language validation blocked correct work twice

One run rejected `repo_commit=<sha>` because the structured metric contained
no Chinese characters. The next run rejected `git diff --check exit 0.` for the
same reason. Both values were literal evidence, not operator prose. The
validator now exempts strict `metric=value` values and literal command exit
records while continuing to require Chinese natural-language summaries.

### P1: Artifact-producing roles lacked one output contract

The semantic and repo-map roles initially did not share the strict worker JSON
schema used by implementation workers. That allowed a complete semantic report
to be placed in a shape the controller could not accept. The strict schema now
applies to implementation, repair, repo-map, and semantic-architecture roles.

### P1: Authoring contracts did not represent semantic preflight correctly

The first generated semantic taskpack put semantic authority fields in
`verification.json`, and the runtime gate rejected semantic-authoring work as
if it were an unresolved implementation task. Template examples, prompt rules,
goal classification, and the semantic-role gate were corrected before the
accepted taskpacks were frozen.

### P2: Total token cost remained high

The full experiment used `3,137,215` tokens: `3,059,229` input and `77,986`
output. The model-bearing runtime runs used `2,501,296` tokens including the
semantic preflight; taskpack authoring and invalid authoring attempts accounted
for the remainder. Controller false rejections caused duplicated repo-map and
security work, making recovery correctness a direct cost concern.

## Required Follow-Up

1. Make recovery review authority cover inherited integration deltas, either by
   packaging the original-base-to-current-head diff or by validating a chain of
   prior accepted review decisions.
2. Add a controller-side revalidation path for completed worker results that
   were rejected solely by an upgraded validation rule; do not call the model
   again when the immutable result and worktree remain available.
3. Keep semantic preflight and taskpack authoring costs separate from execution
   costs in benchmark reports.
4. Retain the official-evaluator stop boundary. Do not use aggregate hidden
   scores to infer another Requests patch.

## Evidence

- `result.json` records run status, usage, candidate hash, and official score.
- `frozen-taskpacks/` contains the accepted semantic, implementation, and
  recovery taskpacks.
- `public-verifiers/` contains the digest-pinned public checks.
- `candidate.patch` is the exact patch submitted to the official evaluator.

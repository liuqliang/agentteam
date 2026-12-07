# Taskpack Execution Correctness Hardening

## Decision

The Requests full-taskpack validation exposed three separate contract defects:

1. one release-wide verification command was executed after every partial
   integration patch;
2. an execution taskpack silently resolved a planning-time semantic gap about
   the `security` extra dependency set;
3. an implementation worker could complete the code change but publish
   malformed final JSON.

The runtime now treats verification phase, semantic authority, and worker
publication as explicit contracts. Official hidden evaluator aggregates remain
quality evidence, but they are not model repair instructions.

## Verification Contract

Legacy `taskpack_verification.v1` remains accepted:

```json
{
  "verification_schema_version": "taskpack_verification.v1",
  "command": ["python3", "-m", "unittest", "discover"]
}
```

It preserves the previous behavior: `command` is the per-integration command
and no additional final-candidate command is inferred.

Multi-task or milestone-reviewed work should use
`taskpack_verification.v2`:

```json
{
  "verification_schema_version": "taskpack_verification.v2",
  "task_delta": {
    "command": ["python3", "-m", "unittest", "tests.test_changed_area"]
  },
  "final_candidate": {
    "command": ["python3", "-m", "unittest", "discover"]
  }
}
```

`task_delta` runs after each accepted patch is applied to the cumulative
integration baseline. `final_candidate` runs once, after all backlog tasks and
milestone reviewers are done. A final failure sets
`final_verification_failed`; it does not retry workers whose task-level patch
and verification already passed.

When focused checks differ by task, a backlog item may declare
`task_delta_verification_command`. The scheduler uses that command for the
task and falls back to `verification.task_delta.command` only when the task has
no override. Worker-proposed verification additions remain supplemental.

## Semantic Authority Contract

A v2 verification taskpack must declare:

- requirement IDs with source references;
- semantic gaps with `open` or `resolved` status;
- resolution evidence and resolver role for every resolved gap;
- per-task requirement IDs;
- an acceptance binding for every acceptance criterion.

An ordinary implementation taskpack cannot be frozen while a semantic gap is
open. A semantic-only taskpack may assign the unresolved work to
`semantic_architecture_agent`; its evidence is then used to author a new
implementation taskpack. This preserves semantic authority without requiring
the implementation worker to rewrite the frozen contract.

For the Requests plan, the exact `security` extra dependency set remains a
semantic gap until repository-local compatibility evidence resolves it. The
runtime must not infer that Certifi belongs in that extra merely because
Requests can use Certifi at runtime.

## Worker Publication Contract

Codex `implementation_worker` and `repair_worker` invocations now receive a
controller-published JSON Schema through `--output-schema`. The final envelope
requires:

- `result_status` and repository-relative `changed_files`;
- `output.schema_version=agentteam_worker_output.v1`;
- a structured Chinese operator summary;
- structured evidence and missing-evidence fields;
- structured verification additions;
- optional manual-gate, permission-request, and deferred-verification fields.

The existing runtime semantic, scope, diff, and deliverable checks remain in
place after provider-side schema enforcement.

## Evaluator Feedback Boundary

The controller classifies evaluator outcomes as follows:

| Evidence | Automatic model repair | Controller action |
| --- | --- | --- |
| Public deterministic failure with retained evidence | At most one | Evidence-bound repair |
| Candidate patch incompatibility | At most one | Evidence-bound repair |
| Hidden aggregate failure | Never | Reject candidate |
| Evaluator or infrastructure failure | Never | Optional model-free repeat |
| Aggregate instability across identical repeats | Never | Quarantine evaluation |

Only aggregate score fields are retained for hidden evaluation. Hidden test
content and speculative failure interpretation are not exposed to workers.

## Validation

The synthetic integration regression uses three dependent tasks. It proves:

- three task-delta checks run against one cumulative integration baseline;
- one final-candidate check runs after all three tasks;
- a final-candidate failure leaves the three worker outcomes intact;
- repeated completion calls do not rerun final verification.

Focused tests cover v1 compatibility, v2 semantic bindings, semantic-gap
evidence, strict worker schemas, evaluator feedback classification, and Phase 3
pilot compatibility.

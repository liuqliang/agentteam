# Long-Cycle Token Reduction V1

Status: provider-free implementation completed; paid comparison pending a
separate execution decision.

## Decision

- Decision ID: `DEC-long-cycle-token-reduction-v1`
- Preserve AgentTeam's purpose: execute long, ambiguous goals through durable
  decisions, handoffs, recovery, and controller gates.
- Reduce repeated model context without replacing semantic work with a rigid
  command script.
- Do not add fixed checkpoints, a universal hard tool-call cutoff, or a new
  provider invocation in this phase.
- Source merge, push, and release activation remain operator-controlled.

## Baseline

The retained v2 recovery worker invocation
`INV-851a5e53e3d44cc18c79ca67f48ba185` reported:

- `6,353,058` total tokens;
- `6,317,110` input tokens;
- `6,160,640` cached input tokens;
- `156,470` uncached input tokens;
- `35,948` output tokens, including `9,230` reasoning tokens;
- `1,101` seconds wall time.

The raw Codex JSONL contains one terminal usage event, so this is not an
AgentTeam aggregation error. It contains 57 completed command executions and
10 file changes. The worker made 30 exploration commands before its first
file change.

The generated `repo_context.v1` was 50,808 bytes. Its largest avoidable
sections were 75 candidate tests and 70 detailed warnings. A prototype worker
view retaining selected files, the first 12 ranked tests, task-scope structure,
and warning kinds was 17,551 bytes in the same pretty-printed form, a 65.46%
reduction.

Worker-side verification also duplicated controller work: the transcript ran
the focused pursue suite repeatedly, the complete taskpack suite twice, and
repository-wide discovery once. The runtime later performs its own frozen
integration verification.

## Diagnosis

The primary cost is repeated model continuation over a growing conversation,
not the initial mailbox prompt and not artifact persistence. Provider caching
reduces uncached work but provider-reported input still counts the cached prefix
on every continuation.

Three structural contributors are independently addressable:

1. worker-visible repository grounding contains audit detail that is not needed
   for initial file selection;
2. the worker and controller both perform broad acceptance verification;
3. existing reports expose totals but do not deterministically expose tool
   rounds, output volume, exploration before editing, or repeated reads.

The earlier `tool_output_token_limit=4000` causal screen did not control total
orchestrated cost. It remains useful as an isolated treatment, but it is not a
sufficient default and is not bundled into this change.

## Provider-Free Treatment

### Compact worker repository context

Retain full `repo_context.v1` as controller and audit evidence. Generate a
separate `repo_context_worker_view.v1` and dispatch that path to the worker.
The view must retain:

- task and role identity;
- a pointer to the full context and repository-map manifest;
- all selected files;
- at most 12 ranked candidate tests plus an omitted count;
- compact repository and task-scope summaries;
- warning count and warning kinds, without repeated warning payloads.

The worker may open the full context when the compact view is insufficient;
that access remains possible and observable. The compact view is a default
starting point, not a semantic authority replacement.

### Verification ownership

The dispatch contract must state that the worker owns implementation-facing
focused checks and any newly introduced regression tests. The controller owns
the frozen taskpack verification command after isolated integration. A worker
must not rerun the frozen full command merely to duplicate the controller, but
may report additional focused commands through `verification_additions`.

This changes who executes an already-frozen command; it does not ask the
runtime to infer test semantics.

### Deterministic invocation profile

Add an offline profile derived from retained Codex JSONL. It must report:

- authoritative provider usage;
- completed command and file-change counts;
- command-output character totals and maxima;
- commands before the first file change;
- broad source-reading, repository-context, Git, and verification categories;
- repeated referenced paths when they can be extracted conservatively;
- malformed evidence without inventing missing values.

The profile is diagnostic projection, not the source of token authority.

## Provider-Free Acceptance

1. Existing full repository-context artifacts remain unchanged and readable.
2. The worker view is deterministic, points to the full artifact, retains all
   selected files, and enforces the candidate-test and warning-detail bounds.
3. Dispatch and worker prompts expose controller-owned frozen verification and
   focused worker verification without embedding repository-specific commands.
4. The retained v2 JSONL produces the exact terminal token totals and the
   observed 57 command, 10 file-change, and 30 pre-change command counts.
5. Focused tests and complete provider-free discovery pass with no model call.

## Paid Comparison Gate

Provider-free acceptance proves that less context is presented by default and
that duplicate broad verification is no longer requested. It does not prove a
token reduction.

A later decision may authorize one matched task comparison. Hold model,
reasoning profile, source commit, goal, taskpack semantics, resource envelope,
and acceptance command constant. Compare at minimum total input, cached input,
uncached input, output, tool rounds, wall time, patch acceptance, and final
verification. Do not claim improvement if quality regresses or provider usage
is incomplete.

## Implementation Evidence

- The offline profiler reproduced the retained v2 terminal usage exactly and
  measured 57 completed commands, 10 file changes, 30 commands before the first
  change, and 301,101 command-output characters.
- Against a temporary copy of the retained v2 context, the final compact worker
  view retained all 8 selected files and reduced `50,709` bytes to `10,988`
  bytes (`78.33%`). It exposed 12 of 75 ranked candidate tests, recorded 63
  omitted tests, and reduced 70 warning records to 3 warning kinds.
- Repository-map agents and frozen experiment runs retain the full legacy
  context by default. Ordinary implementation workers receive the compact view
  with an explicit pointer to the full context.
- The normal two-phase dispatch records `verification_ownership.v1`; taskpack
  authoring and worker prompts assign focused checks to the worker and frozen
  integrated verification to the controller.
- Focused regression tests passed. Complete provider-free discovery ran 1,269
  tests in 184.059 seconds with 7 skips and no failures.
- No model provider was called by this implementation or its verification.

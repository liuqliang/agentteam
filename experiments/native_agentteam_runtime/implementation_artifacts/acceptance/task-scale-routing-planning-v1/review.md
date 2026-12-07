# Task Scale Routing Planning Review

## Result

The planning-only experiment completed for Requests, Dask, and DVC. No
implementation worker, target test, candidate patch, merge, or push was
performed. All three target repository snapshots remained clean.

The accepted planning documents pass both the JSON schema and a deterministic
semantic-graph audit covering unique identifiers, bidirectional requirement
references, dependency existence, dependency cycles, risk ordering, task-size
caps, and recomputed coverage totals.

| Instance | Historical proxy | New scale | Requirements | Milestones | Tasks | Milestone risk |
| --- | --- | --- | ---: | ---: | ---: | --- |
| Requests | `high/L3`, 15 PR records | `S2` | 4 | 3 | 3 | 1 `L1`, 2 `L2` |
| Dask | `low/L1`, 0 PR records | `S3` | 39 | 10 | 30 | 4 `L1`, 6 `L2` |
| DVC | `medium/L2`, 3 PR records | `S2` | 7 | 3 | 5 | 1 `L1`, 2 `L2` |

The old labels and new labels are not equivalent scales. The comparison is
still decisive at the two extremes: the PR-record proxy materially overstated
Requests and severely understated Dask. DVC was broadly aligned at the
whole-goal level.

## Misclassification Findings

### Requests

The public goal contains three bounded capability groups: optional security
dependencies and CA selection, `ProtocolError` normalization, and redirect
cycle handling. These require multiple modules and verification surfaces, so
the goal is `S2`, but none of the inspected requirements exposes unresolved
architecture authority. The historical `L3` route was therefore too strong.

### Dask

The public goal contains 39 explicit obligations spanning configuration,
DataFrame and GroupBy behavior, JSON/HDF/Parquet IO, array randomness,
compatibility, packaging, CI, documentation, and distributed tests. It cannot
plausibly close as one `L1` worker task. The new plan classifies it as `S3` and
preserves `L2` review at six milestone boundaries while keeping individual
worker slices at `L0` through `L2`.

The 30-task result is coverage-complete and each task owns at most three
requirements. It may nevertheless be overfragmented. Before execution, an
anti-fragmentation review should check whether adjacent tasks share the same
read scope, write scope, verification surface, and rollback boundary. This is
different from reducing the goal back to one task.

### DVC

The goal separates into Windows packaging, shared `--no-download` behavior,
and recursive-list performance. Contributor attribution and the changelog URL
are retained as non-implementation records. `S2` with three milestones is
consistent with the public scope, while milestone risks distinguish the
localized workflow change from the two cross-module behavior changes.

## Planner Reliability Findings

The first generated documents were JSON-schema-valid but not safe to freeze:

- requirement records referred to task aliases that did not match actual task
  identifiers;
- the DVC plan contained duplicate task IDs and self-dependencies;
- the first Requests plan counted release title/date metadata as substantive
  requirements;
- the first Dask plan used `L3` for technically difficult work even though no
  architecture or semantic authority decision was missing.

This proves that model-authored task documents require deterministic semantic
validation after generation. JSON schema validation alone cannot establish
graph closure or correct risk semantics.

The experiment also exposed an input-isolation defect during repair: referring
to an authorized input concept in a prompt did not prevent a planner from
searching neighboring temporary files. Worker-visible task input must be
materialized in a physically isolated directory; prompt instructions are not
an access-control boundary.

## Decision

Keep the three independent axes:

- `goal_scale` (`S0`-`S3`) determines planning horizon and whether milestones
  are required;
- `milestone_risk` (`L0`-`L3`) determines integration and authority review;
- `worker_risk` (`L0`-`L3`) applies only to one bounded implementation slice.

Do not route work from PR count, benchmark stratum, file count, or one generic
complexity label. Before a generated taskpack can be frozen, require physical
input isolation, deterministic semantic-graph validation, complete public
requirement coverage, and an explicit anti-overfragmentation review.

These plans remain planning artifacts. They have not been frozen as executable
taskpacks, and their implementation quality has not been tested.

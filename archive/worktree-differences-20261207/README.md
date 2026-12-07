# Archived worktree changes

Each patch represents one working file relative to the recorded worktree HEAD. The 26 entries are alternatives from separate experiments. Apply individual patches to their matching bases. The index gives the source worktree, commit, path and Git blob IDs for verification. The local retirement archive preserves the original base commits.

For single-file recovery from master, read the before blob with `git cat-file blob <before>`, or decompress `base-blobs/<before>.gz` when the object is absent. Create that file at the indexed path (leave it absent for a null before ID), then use `git apply` and verify the resulting blob with `git hash-object`.

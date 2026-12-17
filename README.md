# GitOps Lab: tell “seen” from “ready”

A tiny offline lesson in reading controller evidence. It compares a desired
release pinned to a synthetic commit with a captured controller snapshot. It
never contacts a cluster, runs Git, applies a manifest, writes input files,
or verifies the authenticity of a snapshot. Python 3.10+; no dependencies.

```sh
python -B reconcile.py desired.example.json rolling.example.json
python -B reconcile.py desired.example.json ready.example.json
python -B -m unittest -v
```

The first command exits **1**: the controller has seen the desired revision,
but the API has not observed its current generation and the worker has no ready
replica. The second exits **0** with both workloads ready. Invalid input exits
**2**. Output is JSON.

## What the comparison means

The inputs are complete snapshots for one explicit workload set, not partial
cluster exports. For the same revision, an absent desired workload is
`not_observed` (not proof of deletion); an extra observation is flagged, never
pruned. Each workload is named by namespace and name. Its fingerprint is
SHA-256 over the canonical compact JSON of those two fields plus desired
replicas and the pinned image digest. This fingerprint is not a Git object hash,
a manifest hash, an image verification service, or a signature. To print the
desired fingerprints for manual comparison:

```sh
python -B reconcile.py desired.example.json
```

On the same revision, spec mismatch outranks generation lag, which outranks a
replica mismatch. An unaligned revision yields `unverified_revision`, not a
verdict about drift. Replica equality here is a deliberately strict completion
criterion for the fixture, not a statement about how a real Kubernetes surge or
rollout should be classified. There are no health probes, traffic checks,
rollbacks, or deployment credentials.

## Try a complete reconciliation

Copy `rolling.example.json` to a scratch file. Change only the API
`observed_generation` from 2 to 3 and rerun against the scratch copy. The API
should become `ready`; the worker still blocks the release. Set the worker's
`ready_replicas` to 1 and check that the command now exits 0. Finally, change
one hex digit of the scratch `seen_commit`: the same healthy-looking counters
are no longer evidence for this desired release.

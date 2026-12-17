#!/usr/bin/env python3
"""Compare a synthetic controller snapshot with a pinned desired release."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

COMMIT = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
MAX_INPUT = 256 * 1024


def pairs(entries):
    result = {}
    for key, value in entries:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read(path):
    with path.open("rb") as source:
        data = source.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("input larger than 256 KiB")
    return json.loads(data.decode("utf-8"), object_pairs_hook=pairs)


def fields(value, expected, label):
    if not isinstance(value, dict) or set(value) != set(expected.split()):
        raise ValueError(f"invalid fields in {label}")
    return value


def match(value, pattern, label):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"invalid {label}")
    return value


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"invalid {label}")
    return value


def name(row):
    return f"{match(row['namespace'], NAME, 'namespace')}/{match(row['name'], NAME, 'workload name')}"


def index(rows, snapshot=False):
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("workloads must be an array of at most 100 entries")
    if not snapshot and not rows:
        raise ValueError("desired workloads must not be empty")
    result = {}
    for item in rows:
        if snapshot:
            fields(item, "namespace name fingerprint generation observed_generation ready_replicas", "observed workload")
            match(item["fingerprint"], DIGEST, "observed fingerprint")
            generation = integer(item["generation"], 1, 2**31 - 1, "generation")
            integer(item["observed_generation"], 0, generation, "observed generation")
            integer(item["ready_replicas"], 0, 10_000, "ready replicas")
        else:
            fields(item, "namespace name image_digest replicas", "desired workload")
            match(item["image_digest"], DIGEST, "image digest")
            integer(item["replicas"], 0, 10_000, "replicas")
        key = name(item)
        if key in result:
            raise ValueError(f"duplicate workload: {key}")
        result[key] = item
    return result


def fingerprint(row):
    canonical = json.dumps(row, sort_keys=True, separators=(",", ":")).encode("ascii")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def assess(desired, observed):
    fields(desired, "commit workloads", "desired release")
    fields(observed, "seen_commit workloads", "controller snapshot")
    revision = match(desired["commit"], COMMIT, "desired commit")
    seen = match(observed["seen_commit"], COMMIT, "seen commit")
    wanted = index(desired["workloads"])
    actual = index(observed["workloads"], snapshot=True)
    aligned = revision == seen
    results = []
    for key in sorted(wanted.keys() | actual.keys()):
        spec, sample = wanted.get(key), actual.get(key)
        target = fingerprint(spec) if spec is not None else None
        if not aligned:
            state = "unverified_revision"
        elif spec is None:
            state = "unexpected_observation"
        elif sample is None:
            state = "not_observed"
        elif sample["fingerprint"] != target:
            state = "spec_mismatch"
        elif sample["observed_generation"] != sample["generation"]:
            state = "awaiting_observation"
        elif sample["ready_replicas"] != spec["replicas"]:
            state = "replica_count_mismatch"
        else:
            state = "ready"
        results.append({
            "workload": key, "status": state, "desired_fingerprint": target,
            "observed_fingerprint": None if sample is None else sample["fingerprint"],
            "desired_replicas": None if spec is None else spec["replicas"],
            "ready_replicas": None if sample is None else sample["ready_replicas"],
        })
    ready = aligned and all(row["status"] == "ready" for row in results)
    return {"desired_commit": revision, "seen_commit": seen, "revision_aligned": aligned,
            "ready": ready, "workloads": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("desired", type=Path)
    parser.add_argument("observed", type=Path, nargs="?", help="captured synthetic controller snapshot")
    args = parser.parse_args(argv)
    try:
        desired = read(args.desired)
        if args.observed is None:
            fields(desired, "commit workloads", "desired release")
            match(desired["commit"], COMMIT, "desired commit")
            output = {key: fingerprint(row) for key, row in sorted(index(desired["workloads"]).items())}
            code = 0
        else:
            output = assess(desired, read(args.observed))
            code = 0 if output["ready"] else 1
    except (OSError, ValueError, RecursionError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())

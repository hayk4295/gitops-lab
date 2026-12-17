import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DESIRED = ROOT / "desired.example.json"
READY = ROOT / "ready.example.json"
ROLLING = ROOT / "rolling.example.json"


class ReconciliationCLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(ROOT / "reconcile.py"), *args],
                              text=True, capture_output=True, check=False, timeout=5)

    def changed(self, source, mutate):
        obj = json.loads(source.read_text())
        mutate(obj)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        p = Path(directory.name) / "sample.json"
        p.write_text(json.dumps(obj))
        return p

    def report(self, observed, status, desired=DESIRED):
        process = self.run_cli(desired, observed)
        self.assertEqual(process.returncode, status, process.stderr)
        return json.loads(process.stdout)

    def test_rolling_is_not_ready(self):
        out = self.report(ROLLING, 1)
        self.assertFalse(out["ready"])
        self.assertEqual([x["status"] for x in out["workloads"]],
                         ["awaiting_observation", "replica_count_mismatch"])

    def test_ready_fixture(self):
        self.assertTrue(self.report(READY, 0)["ready"])

    def test_mismatched_commit_does_not_claim_spec_diff(self):
        sample = self.changed(READY, lambda x: x.update(seen_commit="b" * 40, workloads=[]))
        out = self.report(sample, 1)
        self.assertFalse(out["revision_aligned"])
        self.assertEqual({x["status"] for x in out["workloads"]}, {"unverified_revision"})

    def test_spec_mismatch_even_when_ready_replicas_match(self):
        sample = self.changed(READY, lambda x: x["workloads"][0].update(fingerprint="sha256:" + "3" * 64))
        self.assertEqual(self.report(sample, 1)["workloads"][0]["status"], "spec_mismatch")

    def test_missing_and_unexpected_are_separate(self):
        sample = self.changed(READY, lambda x: x["workloads"][0].update(name="other"))
        self.assertEqual([row["status"] for row in self.report(sample, 1)["workloads"]],
                         ["not_observed", "unexpected_observation", "ready"])

    def test_boolean_readiness_rejected(self):
        sample = self.changed(READY, lambda x: x["workloads"][0].update(ready_replicas=True))
        out = self.run_cli(DESIRED, sample)
        self.assertEqual(out.returncode, 2)
        self.assertIn("invalid ready replicas", out.stderr)

    def test_future_generation_rejected(self):
        sample = self.changed(READY, lambda x: x["workloads"][0].update(observed_generation=4))
        self.assertEqual(self.run_cli(DESIRED, sample).returncode, 2)

    def test_duplicate_workload_rejected(self):
        sample = self.changed(READY, lambda x: x["workloads"].append(x["workloads"][0]))
        self.assertEqual(self.run_cli(DESIRED, sample).returncode, 2)

    def test_no_empty_desired_release(self):
        sample = self.changed(DESIRED, lambda x: x.update(workloads=[]))
        self.assertEqual(self.run_cli(sample, READY).returncode, 2)

    def test_fingerprint_canonical_and_changes_with_replicas(self):
        first = json.loads(self.run_cli(DESIRED).stdout)
        reordered = self.changed(DESIRED, lambda x: x["workloads"].reverse())
        self.assertEqual(first, json.loads(self.run_cli(reordered).stdout))
        changed = self.changed(DESIRED, lambda x: x["workloads"][0].update(replicas=3))
        new = json.loads(self.run_cli(changed).stdout)
        self.assertNotEqual(new["demo/api"], first["demo/api"])
        self.assertEqual(new["demo/worker"], first["demo/worker"])

    def test_rolling_fixture_is_not_written(self):
        before = ROLLING.read_bytes()
        self.report(ROLLING, 1)
        self.assertEqual(ROLLING.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

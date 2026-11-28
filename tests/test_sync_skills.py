"""Skill sync tests: fast-forward safety, junction identity, copy drift, reports."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_skills as s


class FakeGit:
    """Replays canned git responses in call order; unknown calls return ''."""

    def __init__(self, mapping):
        self.mapping = {k: list(v) if isinstance(v, list) else [v]
                        for k, v in mapping.items()}
        self.calls = []

    def __call__(self, path, *args, timeout=120):
        key = tuple(args)
        self.calls.append(key)
        queue = self.mapping.get(key)
        if not queue:
            return ""
        value = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(value, Exception):
            raise value
        return value


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / "SKILL.md").write_text("skill v1", encoding="utf-8")
        (self.repo / "capabilities.json").write_text("{}", encoding="utf-8")

    def remote_map(self, head="aaa", tip="aaa", counts="0\t0", status=""):
        return {
            ("fetch", "--prune", "origin"): "",
            ("rev-parse", "HEAD"): head,
            ("rev-parse", "origin/main"): tip,
            ("rev-list", "--left-right", "--count", "HEAD...origin/main"): counts,
            ("status", "--porcelain"): status,
        }

    def test_up_to_date_and_fast_forward(self):
        fake = FakeGit(self.remote_map())
        with patch.object(s, "git", fake):
            report = s.sync_main(self.repo, "main")
        self.assertEqual(report["action"], "up-to-date")
        self.assertTrue(report["up_to_date"])

        fake = FakeGit({**self.remote_map(head="aaa", tip="bbb", counts="0\t2"),
                        ("merge", "--ff-only", "origin/main"): ""})
        with patch.object(s, "git", fake):
            report = s.sync_main(self.repo, "main")
        self.assertEqual(report["action"], "fast-forwarded")
        self.assertIn(("merge", "--ff-only", "origin/main"), fake.calls)

    def test_dirty_and_diverged_are_blocked_without_merge(self):
        fake = FakeGit({**self.remote_map(tip="bbb", counts="0\t2"), ("status", "--porcelain"): " M x"})
        with patch.object(s, "git", fake):
            report = s.sync_main(self.repo, "main")
        self.assertEqual(report["action"], "blocked")
        self.assertIn("未提交", report["reason"])
        self.assertNotIn(("merge", "--ff-only", "origin/main"), fake.calls)

        fake = FakeGit(self.remote_map(tip="bbb", counts="3\t1"))
        with patch.object(s, "git", fake):
            report = s.sync_main(self.repo, "main")
        self.assertEqual(report["action"], "blocked")
        self.assertIn("独有提交", report["reason"])

    def test_missing_remote_ref_and_non_repo(self):
        fake = FakeGit(self.remote_map(tip=""))
        with patch.object(s, "git", fake):
            with self.assertRaises(s.SyncError):
                s.remote_state(self.repo, "main")
        with self.assertRaises(s.SyncError):
            s.sync_main(self.root / "nowhere", "main")

    def test_clone_check_only_leaves_behind_checkout_intact(self):
        fake = FakeGit(self.remote_map(head="aaa", tip="bbb", counts="0\t1"))
        with patch.object(s, "git", fake):
            report = s.check_copy(self.repo, self.root, "bbb", check_only=True)
        self.assertFalse(report["ok"])
        self.assertEqual(report["action"], "checked")
        self.assertNotIn(("merge", "--ff-only", "origin/main"), fake.calls)

    def test_classify_junction_clone_copy_missing(self):
        main = self.root / "main"
        main.mkdir()
        (main / "SKILL.md").write_text("skill v1", encoding="utf-8")
        junction = self.root / "junction"
        junction.mkdir()
        self.assertEqual(s.classify(junction, main)["kind"], "copy")
        with (
            patch.object(s, "is_junction", return_value=True),
            patch.object(s.os.path, "realpath", return_value=str(main)),
        ):
            info = s.classify(junction, main)
        self.assertEqual(info["kind"], "junction")
        self.assertTrue(info["points_to_main"])
        with (
            patch.object(s, "is_junction", return_value=True),
            patch.object(s.os.path, "realpath",
                         side_effect=lambda path: str(self.root / "other") if Path(path) == junction else path),
        ):
            info = s.classify(junction, main)
        self.assertFalse(info["points_to_main"])
        self.assertEqual(s.classify(self.repo, main)["kind"], "clone")
        self.assertEqual(s.classify(self.root / "nope", main)["kind"], "missing")

    def test_check_copy_reports_drift_and_never_overwrites(self):
        main = self.repo
        copy = self.root / "copy"
        copy.mkdir(parents=True)
        (copy / "SKILL.md").write_text("skill OLD", encoding="utf-8")
        report = s.check_copy(copy, main, None, "main", do_fetch=False)
        self.assertEqual(report["kind"], "copy")
        self.assertFalse(report["in_sync"])
        self.assertEqual(report["action"], "left-alone")
        self.assertIn("不自动覆盖", report["error"])
        (copy / "SKILL.md").write_text("skill v1", encoding="utf-8")
        self.assertTrue(s.check_copy(copy, main, None)["ok"])
        self.assertFalse(s.check_copy(self.root / "missing", main, None)["ok"])

    def test_run_collects_errors_and_check_only_skips_merge(self):
        home = self.root / "home"
        (home / ".codex/skills/unreal-editor-mcp").mkdir(parents=True)
        (home / ".codex/skills/unreal-editor-mcp/SKILL.md").write_text("old", encoding="utf-8")
        fake = FakeGit(self.remote_map())
        with patch.object(s, "git", fake), patch.object(s, "HOME", home):
            report = s.run(self.repo, "main", False, True, (), True, True)
        self.assertFalse(report["ok"])
        self.assertTrue(any("不自动覆盖" in e for e in report["errors"]))
        self.assertNotIn(("merge", "--ff-only", "origin/main"), fake.calls)
        with patch.object(s, "git", fake), patch("sys.stdout"):
            code = s.main(["--repo", str(self.repo), "--offline", "--json",
                           "--no-codex", "--no-antigravity"])
        self.assertIn(code, (0, 1))

    def test_remote_state_failure_surfaces_as_json_error(self):
        fake = FakeGit({("fetch", "--prune", "origin"): s.SyncError("network down")})
        with patch.object(s, "git", fake), patch("sys.stdout") as out:
            code = s.main(["--repo", str(self.repo), "--json"])
        self.assertEqual(code, 1)
        payload = json.loads(out.write.call_args.args[0])
        self.assertFalse(payload["ok"])
        self.assertIn("network down", payload["error"])


if __name__ == "__main__":
    unittest.main()

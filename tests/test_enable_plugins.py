"""Synthetic descriptor/transaction tests; no UE installation or editor required."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import enable_plugins as e


class ActivationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.engine = root / "UE"
        self.project = root / "Game" / "Game.uproject"
        self.project.parent.mkdir()
        self.original = {"EngineAssociation": "5.8", "Custom": {"keep": True},
                         "Plugins": [{"Name": "Unrelated", "Enabled": False, "Custom": 7},
                                     {"Name": "McpExample", "Enabled": False}]}
        self.raw = self.write(self.project, self.original)
        self.write(self.engine / "Engine/Build/Build.version",
                   {"MajorVersion": 5, "MinorVersion": 8, "PatchVersion": 4})
        self.plugin("McpExample", {"EngineVersion": "5.8.0", "Plugins": [
            {"Name": "Required", "Enabled": True},
            {"Name": "OptionalMissing", "Enabled": True, "Optional": True},
            {"Name": "ExcludedMissing", "Enabled": True, "PlatformAllowList": ["Linux"]}]})
        self.plugin("Required", {})

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(data).encode("utf-8")
        path.write_bytes(raw)
        return raw

    def plugin(self, name, descriptor, engine=False):
        root = self.engine / "Engine/Plugins" if engine else self.project.parent / "Plugins"
        return self.write(root / name / (name + ".uplugin"), descriptor)

    def plan(self, names=("McpExample",)):
        return e.make_plan(self.project, self.engine, names, self.project.read_bytes())

    def test_dependencies_and_preservation(self):
        data, report = self.plan()
        self.assertEqual([x["name"] for x in report["changes"]], ["Required", "McpExample"])
        self.assertEqual(data["Custom"], self.original["Custom"])
        self.assertEqual(data["Plugins"][0], self.original["Plugins"][0])
        self.assertEqual(self.project.read_bytes(), self.raw)

    def test_apply_restore_and_idempotence(self):
        data, report = self.plan()
        with patch.object(e, "snapshot", return_value={"processes": []}):
            e.apply_plan(self.project, self.raw, data, report, report["before_sha256"])
            self.assertEqual(report["state"], "enabled_in_project_not_load_verified")
            _, second = self.plan()
            self.assertEqual(second["changes"], [])
            self.assertEqual(e.read_json(Path(report["rollback"]["backup"])), self.original)
            e.restore(self.project, Path(report["manifest"]))
        self.assertEqual(self.project.read_bytes(), self.raw)

    def test_rollback_refuses_other_edits(self):
        data, report = self.plan()
        with patch.object(e, "snapshot", return_value={"processes": []}):
            e.apply_plan(self.project, self.raw, data, report, report["before_sha256"])
            current = self.project.read_bytes() + b" "
            self.project.write_bytes(current)
            with self.assertRaisesRegex(RuntimeError, "changed after"):
                e.restore(self.project, Path(report["manifest"]))
        self.assertEqual(self.project.read_bytes(), current)

    def test_unsafe_snapshot(self):
        for processes in ([{"CommandLine": None}],
                          [{"CommandLine": f'UnrealEditor.exe "{self.project}"'}]):
            data, report = self.plan()
            with patch.object(e, "snapshot", return_value={"processes": processes}):
                with self.assertRaises(RuntimeError):
                    e.apply_plan(self.project, self.raw, data, report, report["before_sha256"])
            self.assertEqual(self.project.read_bytes(), self.raw)

    def test_mismatch_and_ambiguity(self):
        self.plugin("McpExample", {"EngineVersion": "5.7.0"})
        with self.assertRaisesRegex(ValueError, "EngineVersion"):
            self.plan()
        self.plugin("McpExample", {})
        self.plugin("McpExample", {}, engine=True)
        with self.assertRaisesRegex(ValueError, "found 2"):
            self.plan()

    def test_missing_and_concurrent_changes(self):
        with self.assertRaisesRegex(ValueError, "found 0"):
            self.plan(("NotInstalled",))
        data, report = self.plan()
        with patch.object(e, "snapshot", return_value={"processes": []}):
            with self.assertRaisesRegex(RuntimeError, "since dry run"):
                e.apply_plan(self.project, self.raw, data, report, "invalid")
            current = self.raw + b" "
            self.project.write_bytes(current)
            with self.assertRaisesRegex(RuntimeError, "concurrently"):
                e.apply_plan(self.project, self.raw, data, report, report["before_sha256"])
        self.assertEqual(self.project.read_bytes(), current)


if __name__ == "__main__":
    unittest.main()

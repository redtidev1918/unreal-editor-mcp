"""Launch/reuse regression tests: engine resolution, reuse, readiness, timeouts."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import launch_editor as le


class LaunchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.project = self.root / "Game" / "Game.uproject"
        self.write(self.project, '{"EngineAssociation":"5.4","Plugins":[],}')
        self.engine = self.root / "UE_5.4"
        self.exe = self.engine / "Engine/Binaries/Win64/UnrealEditor.exe"
        self.write(self.engine / "Engine/Build/Build.version",
                   '{"MajorVersion":5,"MinorVersion":4,"PatchVersion":4,"Changelist":35576357,}')
        self.write(self.exe, "stub")
        self.snap = {"processes": [], "listeners": []}

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def installs(self, *dirs):
        return [{"AppName": d.name, "InstallLocation": str(d)} for d in dirs]

    def ready_report(self, pid=100, url="http://127.0.0.1:22380/mcp"):
        return {"errors": [], "editor_pids": [pid],
                "http_candidates": [{"url": url, "listener_pids": [pid],
                                     "provider_hint": "PinWright",
                                     "auth": {"scheme": "bearer",
                                              "token_file": "t"}}]}

    def test_engine_from_launcher_ignores_other_versions(self):
        other = self.root / "UE_5.8"
        self.write(other / "Engine/Build/Build.version",
                   '{"MajorVersion":5,"MinorVersion":8,"PatchVersion":4,"Changelist":58902052,}')
        self.write(other / "Engine/Binaries/Win64/UnrealEditor.exe", "stub")
        engine = le.resolve_engine(self.project, installs=self.installs(other, self.engine))
        self.assertEqual(engine, self.engine.resolve())
        self.assertEqual(le.engine_version(engine)["Changelist"], 35576357)

    def test_engine_mismatch_and_ambiguous_install(self):
        other = self.root / "UE_5.8"
        self.write(other / "Engine/Build/Build.version",
                   '{"MajorVersion":5,"MinorVersion":8,"PatchVersion":4,}')
        self.write(other / "Engine/Binaries/Win64/UnrealEditor.exe", "stub")
        with self.assertRaises(le.LaunchError) as caught:
            le.resolve_engine(self.project, installs=self.installs(other))
        self.assertEqual(caught.exception.stage, "engine")
        second = self.root / "UE_5.4_copy"
        self.write(second / "Engine/Build/Build.version",
                   '{"MajorVersion":5,"MinorVersion":4,"PatchVersion":4,}')
        self.write(second / "Engine/Binaries/Win64/UnrealEditor.exe", "stub")
        with self.assertRaises(le.LaunchError) as caught:
            le.resolve_engine(self.project, installs=self.installs(self.engine, second))
        self.assertIn("ambiguous", str(caught.exception))

    def test_explicit_engine_and_registry_association(self):
        self.assertEqual(le.resolve_engine(self.project, self.engine), self.engine.resolve())
        bad = self.root / "NoEngine"
        with self.assertRaises(le.LaunchError):
            le.resolve_engine(self.project, bad)
        self.write(self.project, '{"EngineAssociation":"{GUID-ONLY}","Plugins":[]}')
        with patch.object(le, "registry_engine", return_value=self.engine), \
                patch.object(le, "launcher_installations", return_value=[]):
            self.assertEqual(le.resolve_engine(self.project), self.engine.resolve())
        with patch.object(le, "registry_engine", return_value=None), \
                patch.object(le, "launcher_installations", return_value=[]):
            with self.assertRaises(le.LaunchError):
                le.resolve_engine(self.project)

    def test_running_editor_must_match_full_project_path(self):
        self.snap["processes"] = [
            {"ProcessId": 7, "ExecutablePath": str(self.exe),
             "CommandLine": f'UnrealEditor.exe "{self.project}"'},
            {"ProcessId": 8, "ExecutablePath": str(self.exe),
             "CommandLine": 'UnrealEditor.exe "D:/Other/Game.uproject"'},
        ]
        self.assertEqual([e["pid"] for e in le.running_editors(self.project, self.snap)], [7])

    def test_reuse_running_editor_without_spawning(self):
        self.snap["processes"] = [{"ProcessId": 100, "ExecutablePath": str(self.exe),
                                   "CommandLine": f'UnrealEditor.exe "{self.project}"'}]
        calls = []

        def fake_popen(cmd, **kwargs):
            calls.append(cmd)

        with patch.object(le.discover, "snapshot", return_value=self.snap):
            result = le.prepare(self.project, self.engine, popen=fake_popen,
                                discover_fn=lambda p, e: self.ready_report(),
                                sleeper=lambda s: None)
        self.assertEqual(result["action"], "reused")
        self.assertEqual(result["pid"], 100)
        self.assertEqual(result["candidates"][0]["auth"]["scheme"], "bearer")
        self.assertEqual(calls, [])

    def test_launch_then_wait_for_dynamic_listener(self):
        calls, signals = [], []

        class Proc:
            pid = 4242

            def poll(self):
                return None

        def fake_popen(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return Proc()

        reports = [{"errors": [], "http_candidates": []}, self.ready_report(4242)]

        def fake_discover(project, engine):
            signals.append(1)
            return reports[min(len(signals) - 1, len(reports) - 1)]

        with patch.object(le.discover, "snapshot", return_value=self.snap):
            result = le.prepare(self.project, self.engine, ["-port=1"], popen=fake_popen,
                                discover_fn=fake_discover, sleeper=lambda s: None)
        self.assertEqual(result["action"], "launched")
        self.assertEqual(result["pid"], 4242)
        self.assertGreaterEqual(len(signals), 2)
        self.assertEqual(calls[0][0][:2], [str(self.exe), str(self.project)])
        self.assertIn("-port=1", calls[0][0])
        self.assertTrue(Path(result["launch_log"]).is_file())

    def test_timeout_and_early_exit_are_localised_failures(self):
        class Proc:
            pid = 9

            def __init__(self, alive):
                self._alive = alive

            def poll(self):
                return None if self._alive else 1

        with patch.object(le.discover, "snapshot", return_value=self.snap):
            with self.assertRaises(le.LaunchError) as caught:
                le.prepare(self.project, self.engine, popen=lambda c, **k: Proc(False),
                           discover_fn=lambda p, e: {"errors": [], "http_candidates": []},
                           sleeper=lambda s: None)
            self.assertEqual(caught.exception.stage, "wait")
            self.assertIn("exited", str(caught.exception))
            self.assertIn("log_tail", caught.exception.details)
            with self.assertRaises(le.LaunchError) as caught:
                le.wait_ready(self.project, self.engine, 9, timeout=0, interval=0,
                              discover_fn=lambda p, e: {"errors": ["boom"],
                                                        "http_candidates": []},
                              sleeper=lambda s: None)
            self.assertIn("Timed out", str(caught.exception))
            self.assertEqual(caught.exception.details["discover"]["errors"], ["boom"])

    def test_reports_current_editor_cache_failure(self):
        log = self.project.parent / "Saved/Logs/Game.log"
        def fail(*args, **kwargs):
            self.write(log, "Fatal error: no writable nodes available.")
            raise le.LaunchError("wait", "Editor exited")

        with patch.object(le.discover, "snapshot", return_value=self.snap), \
                patch.object(le, "wait_ready", side_effect=fail), \
                patch.object(le.time, "time", return_value=0), \
                self.assertRaises(le.LaunchError) as caught:
            le.prepare(self.project, self.engine, popen=lambda *a, **k: type("Proc", (), {"pid": 42})())
        self.assertEqual(caught.exception.details["editor_log"], str(log))
        self.assertIn("InstalledNoZenLocalFallback", caught.exception.details["cache_hint"])

    def test_ambiguous_editors_and_dry_run(self):
        self.snap["processes"] = [
            {"ProcessId": pid, "ExecutablePath": str(self.exe),
             "CommandLine": f'UnrealEditor.exe "{self.project}"'} for pid in (1, 2)]
        with patch.object(le.discover, "snapshot", return_value=self.snap):
            with self.assertRaises(le.LaunchError) as caught:
                le.prepare(self.project, self.engine)
        self.assertEqual(caught.exception.stage, "reuse")
        self.snap["processes"] = []
        with patch.object(le.discover, "snapshot", return_value=self.snap), \
                patch.object(le.subprocess, "Popen", side_effect=AssertionError("spawned")):
            result = le.prepare(self.project, self.engine, dry_run=True)
        self.assertEqual(result["action"], "planned")
        self.assertIn("-log", result["command"])

    def test_cli_exit_codes_and_json(self):
        with patch.object(le, "prepare", side_effect=le.LaunchError("engine", "nope")), \
                patch("sys.stdout") as out:
            code = le.main(["--project", str(self.project), "--json"])
        self.assertEqual(code, 1)
        payload = json.loads(out.write.call_args.args[0])
        self.assertEqual((payload["ok"], payload["stage"]), (False, "engine"))


if __name__ == "__main__":
    unittest.main()

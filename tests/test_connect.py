"""Connect orchestration tests: stage failures, routing, endpoint attribution."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import connect as c
import routing

MODEL = routing.load()


class ConnectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.engine = self.root / "UE_5.4"
        (self.engine / "Engine/Binaries/Win64").mkdir(parents=True)
        (self.engine / "Engine/Build").mkdir(parents=True)
        (self.engine / "Engine/Build/Build.version").write_text(
            '{"MajorVersion":5,"MinorVersion":4,"PatchVersion":4,"Changelist":35576357}',
            encoding="utf-8")
        self.project = self.root / "Game/Game.uproject"
        self.project.parent.mkdir(parents=True)
        self.project.write_text('{"EngineAssociation":"5.4","Plugins":[]}', encoding="utf-8")
        self.plugin_dir = self.project.parent / "Plugins/PinWright"
        self.plugin_dir.mkdir(parents=True)
        (self.plugin_dir / "PinWright.uplugin").write_text(
            '{"FriendlyName":"PinWright","VersionName":"1.0.0","EnabledByDefault":true}',
            encoding="utf-8")
        self.token = self.root / "gateway-token"
        self.token.write_text("hidden-token", encoding="utf-8")

    def args(self, **overrides):
        base = dict(project=str(self.project), provider="auto", capability="editor",
                    client="auto", engine=str(self.engine), timeout=5,
                    auto_enable=False, no_register=False, dry_run=False)
        base.update(overrides)
        return argparse.Namespace(**base)

    def deps(self, candidates=None, handshake=None, register=None):
        return {"resolve_engine": lambda project, engine: Path(engine) if engine else self.engine,
                "prepare": lambda project, engine, extra, dry, timeout: {
                    "action": "reused", "pid": 7,
                    "candidates": candidates if candidates is not None else [
                        {"url": "http://127.0.0.1:22380/mcp", "listener_pids": [7],
                         "provider_hint": "PinWright",
                         "auth": {"scheme": "bearer", "token_file": str(self.token)}}]},
                "handshake": handshake or (lambda cand, script_dir, timeout, prefix=None: {
                    "server": {"serverInfo": {"name": "PinWright"}}, "tool_count": 1,
                    "tools_sample": ["call"], "has_call_tool": True}),
                "register": register or (lambda ns: {
                    "ok": True, "name": "pinwright-54",
                    "hosts": [{"host": "dsh", "action": "created"}],
                    "agent_direct_call": "reload needed"}),
                "probe_prefix": [sys.executable]}

    def test_project_and_route_stages(self):
        with self.assertRaises(c.ConnectError) as caught:
            c.connect(self.args(project=str(self.root / "nope.uproject")), MODEL, self.deps())
        self.assertEqual(caught.exception.stage, "project")
        engine58 = self.root / "UE_5.8"
        (engine58 / "Engine/Build").mkdir(parents=True)
        (engine58 / "Engine/Build/Build.version").write_text(
            '{"MajorVersion":5,"MinorVersion":8,"PatchVersion":4}', encoding="utf-8")
        with self.assertRaises(c.ConnectError) as caught:
            c.connect(self.args(engine=str(engine58), capability="animgraph"),
                      MODEL, self.deps())
        self.assertEqual(caught.exception.stage, "plugin")
        with self.assertRaises(c.ConnectError) as caught:
            c.connect(self.args(provider="nwiro", capability="animgraph",
                                engine=str(engine58)), MODEL, self.deps())
        self.assertEqual(caught.exception.stage, "route")

    def test_plugin_missing_and_disabled(self):
        self.plugin_dir.rename(self.root / "moved")
        with self.assertRaises(c.ConnectError) as caught:
            c.connect(self.args(), MODEL, self.deps())
        self.assertEqual(caught.exception.stage, "plugin")
        self.assertIn("not installed", str(caught.exception))

        self.plugin_dir.mkdir(parents=True)
        (self.plugin_dir / "PinWright.uplugin").write_text(
            '{"FriendlyName":"PinWright","VersionName":"1.0.0","EnabledByDefault":false}',
            encoding="utf-8")
        with self.assertRaises(c.ConnectError) as caught:
            c.connect(self.args(), MODEL, self.deps())
        self.assertEqual(caught.exception.stage, "plugin")
        self.assertIn("--auto-enable", caught.exception.details["next"])

    def test_happy_path_pinwright(self):
        result = c.connect(self.args(), MODEL, self.deps())
        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "pinwright")
        self.assertEqual(result["endpoint"], "http://127.0.0.1:22380/mcp")
        self.assertEqual([s["stage"] for s in result["stages"]],
                         ["project", "engine", "route", "plugin", "launch",
                          "service", "handshake", "register", "identity"])
        self.assertTrue(result["stages"][6]["capability_hint"]["ok"])

    def test_endpoint_attribution_requires_matching_hint(self):
        candidates = [
            {"url": "http://127.0.0.1:5353/mcp", "listener_pids": [7],
             "provider_hint": "NwiroIntegrationKit"},
            {"url": "http://127.0.0.1:22380/mcp", "listener_pids": [7],
             "provider_hint": "PinWright"},
        ]
        result = c.connect(self.args(), MODEL, self.deps(candidates=candidates))
        self.assertEqual(result["endpoint"], "http://127.0.0.1:22380/mcp")
        self.assertEqual(result["stages"][5]["attributed_by"], "provider_hint")
        with self.assertRaises(c.ConnectError) as caught:
            c.connect(self.args(), MODEL, self.deps(candidates=[
                {"url": "http://127.0.0.1:8000/mcp", "listener_pids": [1]},
                {"url": "http://127.0.0.1:9316/mcp", "listener_pids": [2]}]))
        self.assertEqual(caught.exception.stage, "service")
        with self.assertRaises(c.ConnectError):
            c.select_candidate(candidates[:1], "pinwright")

    def test_handshake_failure_stops_before_registration(self):
        called = []

        def failing(cand, script_dir, timeout, prefix=None):
            raise c.ConnectError("handshake", "MCP handshake failed", returncode=3)

        with self.assertRaises(c.ConnectError) as caught:
            c.connect(self.args(), MODEL, self.deps(handshake=failing,
                                                    register=lambda ns: called.append(ns)))
        self.assertEqual(caught.exception.stage, "handshake")
        self.assertEqual(called, [])

    def test_probe_records_parsing(self):
        parsed = c.parse_probe_records([
            {"serverInfo": {"name": "PinWright"}},
            {"name": "call", "inputSchema": {}},
            {"name": "other", "inputSchema": {}}])
        self.assertEqual(parsed["tool_count"], 2)
        self.assertEqual(parsed["tools_sample"], ["call", "other"])
        self.assertTrue(parsed["has_call_tool"])
        self.assertEqual(c.parse_probe_records([])["tool_count"], 0)

    def test_capability_hint_and_probe_prefix(self):
        hint = c.capability_hint("monolith", "animgraph",
                                 {"tools_sample": ["animation_query", "x"]})
        self.assertTrue(hint["ok"])
        self.assertFalse(c.capability_hint("monolith", "umg",
                                           {"tools_sample": ["editor"]})["ok"])
        with patch.dict(sys.modules, {"mcp": object()}):
            self.assertEqual(c.probe_command(), [sys.executable])
        with patch.dict(sys.modules, {"mcp": None}), patch.object(c.shutil, "which",
                                                                  return_value=None):
            with self.assertRaises(c.ConnectError) as caught:
                c.probe_command()
        self.assertEqual(caught.exception.stage, "handshake")

    def test_dry_run_and_registration_skipped(self):
        self.project.write_text('{"Plugins":[{"Name":"PinWright","Enabled":false}]}')
        with patch.object(c.subprocess, "run", side_effect=AssertionError("dry run wrote")):
            planned = c.connect(self.args(dry_run=True, auto_enable=True), MODEL, self.deps())
        self.assertEqual(planned["stages"][3]["action"], "planned-enable")
        self.project.write_text('{"Plugins":[]}')
        result = c.connect(self.args(dry_run=True), MODEL, self.deps())
        self.assertTrue(result["dry_run"])
        self.assertTrue(result["stages"][-1]["skipped"])
        result = c.connect(self.args(no_register=True), MODEL, self.deps())
        self.assertIsNone(result["registration"])
        self.assertNotIn("register", [s["stage"] for s in result["stages"]])

    def test_cli_exit_codes_and_token_redaction(self):
        def failing(cand, script_dir, timeout, prefix=None):
            raise c.ConnectError("handshake", "MCP handshake failed",
                                 stderr="Authorization: Bearer hidden-token")

        with patch.object(c, "connect", side_effect=c.ConnectError(
                "handshake", "boom", stderr="Authorization: Bearer hidden-token")), \
                patch("sys.stdout") as out:
            code = c.main(["--project", str(self.project), "--json"])
        payload = json.loads(out.write.call_args.args[0])
        self.assertEqual((code, payload["stage"]), (1, "handshake"))
        self.assertNotIn("hidden-token", out.write.call_args.args[0])


if __name__ == "__main__":
    unittest.main()

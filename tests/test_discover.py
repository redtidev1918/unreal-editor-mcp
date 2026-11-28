"""Synthetic regression tests for UE descriptor parsing and endpoint identity."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import discover as d


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.engine = root / "UE"
        self.project = root / "Game" / "Game.uproject"
        self.write(self.project, '{"EngineAssociation":"5.8","Plugins":[],}')
        self.write(self.engine / "Engine/Build/Build.version",
                   '{"MajorVersion":5,"MinorVersion":8,"PatchVersion":4,}')
        self.write(self.engine / "Engine/Plugins/Nwiro/NwiroIntegrationKit.uplugin",
                   '{"FriendlyName":"Nwiro Integration Kit","VersionName":"1.0.16","Modules":[],}')
        self.write(self.engine / "Engine/Plugins/Other/Other.uplugin", '{"Bad": invalid}')
        self.write(self.project.parent / "Saved/Logs/Game.log", "MCP at http://127.0.0.1:5353/mcp\n")
        exe = self.engine / "Engine/Binaries/Win64/UnrealEditor.exe"
        self.snap = {"processes": [{"ProcessId": 42, "ExecutablePath": str(exe),
                                    "CommandLine": f'UnrealEditor.exe "{self.project}"'}],
                     "listeners": [{"OwningProcess": 42, "LocalPort": 5353,
                                    "LocalAddress": "127.0.0.1"}]}

    def test_absolute_alias_can_identify_same_project(self):
        alias = self.project.parent / "GAME~1.uproject"
        with patch.object(Path, "samefile", autospec=True, return_value=True) as samefile:
            self.assertTrue(d.project_matches(f'UnrealEditor.exe -project="{alias}"', self.project))
            samefile.assert_called_once_with(alias, self.project)
            self.assertFalse(d.project_matches('UnrealEditor.exe Game.uproject', self.project))

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_discover(self):
        with patch.object(d, "snapshot", return_value=self.snap):
            return d.discover(self.project, self.engine)

    def test_trailing_commas_preserve_string_literals(self):
        raw = r'{"text":"literal ,] and ,} and \"quote\"","items":[1,{"x":2,},],}'
        result = d.loads_ue_json(raw)
        self.assertEqual(result, {"text": 'literal ,] and ,} and "quote"',
                                  "items": [1, {"x": 2}]})
        with self.assertRaises(json.JSONDecodeError):
            d.loads_ue_json('{"broken":invalid}')
        for raw in ("[,]", "{,}", "[1,,]"):
            with self.assertRaises(json.JSONDecodeError):
                d.loads_ue_json(raw)

    def test_unrelated_invalid_descriptor_does_not_block(self):
        report = self.run_discover()
        self.assertEqual(report["errors"], [])
        self.assertEqual(len(report["inventory_warnings"]), 1)
        self.assertFalse(report["inventory_warnings"][0]["provider_name_candidate"])
        self.assertEqual(report["plugins_not_load_verified"][0]["version"], "1.0.16")
        self.assertEqual(report["http_candidates"][0]["state"],
                         "pid_match_identity_probe_required")

    def test_candidate_parse_failure_remains_visible(self):
        self.write(self.engine / "Engine/Plugins/Nwiro/NwiroIntegrationKit.uplugin", "{bad")
        report = self.run_discover()
        self.assertTrue(any(x["provider_name_candidate"] for x in report["inventory_warnings"]))
        self.assertEqual(report["plugins_not_load_verified"], [])

    def test_wrong_pid_and_multiple_editors(self):
        self.snap["listeners"][0]["OwningProcess"] = 43
        self.assertEqual(self.run_discover()["http_candidates"][0]["state"], "unverified")
        self.snap["listeners"][0]["OwningProcess"] = 42
        self.snap["processes"].append(dict(self.snap["processes"][0], ProcessId=43))
        self.assertEqual(self.run_discover()["http_candidates"][0]["state"], "unverified")

    def test_same_name_other_worktree(self):
        other = self.project.parent.parent / "Other" / self.project.name
        self.snap["processes"][0]["CommandLine"] = f'UnrealEditor.exe "{other}"'
        self.assertEqual(self.run_discover()["editor_pids"], [])
        self.assertEqual(self.run_discover()["http_candidates"][0]["state"], "unverified")

    def test_engine_mismatch(self):
        self.write(self.project, '{"EngineAssociation":"5.4"}')
        self.assertTrue(self.run_discover()["errors"])
        self.assertEqual(self.run_discover()["http_candidates"][0]["state"], "unverified")

    def test_port_only_mcp_log_lines(self):
        self.write(
            self.project.parent / "Saved/Logs/Game.log",
            "[2026.11.26-08.12.30:294][  0]LogModelContextProtocol: Starting MCP server on port 8000 (override with -ModelContextProtocolPort=N).\n"
            "[2026.11.26-08.12.30:906][  0]LogTemp: Nwiro Integration Kit: MCP server started on port 5353 (209 tools)\n"
            "[2026.11.26-08.12.31:154][  0]LogMonolith: Monolith MCP server listening on port 9316 (attempt 1)\n",
        )
        self.snap["listeners"] = [
            {"OwningProcess": 42, "LocalPort": 8000, "LocalAddress": "127.0.0.1"},
            {"OwningProcess": 42, "LocalPort": 5353, "LocalAddress": "127.0.0.1"},
            {"OwningProcess": 42, "LocalPort": 9316, "LocalAddress": "127.0.0.1"},
        ]
        report = self.run_discover()
        self.assertEqual(report["errors"], [])
        by_url = {c["url"]: c for c in report["http_candidates"]}
        self.assertEqual(
            set(by_url),
            {"http://127.0.0.1:8000/mcp", "http://127.0.0.1:5353/mcp", "http://127.0.0.1:9316/mcp"},
        )
        self.assertEqual(by_url["http://127.0.0.1:8000/mcp"]["state"], "pid_match_identity_probe_required")
        self.assertEqual(by_url["http://127.0.0.1:8000/mcp"]["provider_hint"], "ModelContextProtocol")
        self.assertEqual(by_url["http://127.0.0.1:5353/mcp"]["state"], "pid_match_identity_probe_required")
        self.assertEqual(by_url["http://127.0.0.1:5353/mcp"]["provider_hint"], "NwiroIntegrationKit")
        self.assertEqual(by_url["http://127.0.0.1:9316/mcp"]["state"], "pid_match_identity_probe_required")
        self.assertEqual(by_url["http://127.0.0.1:9316/mcp"]["provider_hint"], "Monolith")

    def test_powershell_source_not_corrupted(self):
        class Result:
            stdout = '{"processes":[],"listeners":[]}'
        with patch.object(d.os, "name", "nt"), patch.object(d.subprocess, "run", return_value=Result()) as run:
            d.snapshot()
        script = run.call_args.args[0][-1]
        self.assertIn(r"\.exe$'", script)
        self.assertEqual(script.count("Get-CimInstance"), 1)
        self.assertEqual(script.count("ConvertTo-Json"), 1)


class GatewayFileDiscoveryTest(unittest.TestCase):
    """PinWright-style providers announce the port in Saved/, not in the editor log."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.engine = root / "UE"
        self.project = root / "Game" / "Game.uproject"
        self.write(self.project, '{"EngineAssociation":"5.4"}')
        self.write(self.engine / "Engine/Build/Build.version",
                   '{"MajorVersion":5,"MinorVersion":4,"PatchVersion":4}')
        self.write(self.project.parent / "Saved/Logs/Game.log", "LogInit: no endpoint here\n")
        exe = self.engine / "Engine/Binaries/Win64/UnrealEditor.exe"
        self.snap = {"processes": [{"ProcessId": 42, "ExecutablePath": str(exe),
                                    "CommandLine": f'UnrealEditor.exe "{self.project}"'}],
                     "listeners": [{"OwningProcess": 42, "LocalPort": 22380,
                                    "LocalAddress": "127.0.0.1"}]}

    write = staticmethod(DiscoveryTest.write)

    def gateway(self, port="22380", token="t" * 64):
        base = self.project.parent / "Saved/PinWright"
        self.write(base / "gateway-port", port)
        if token is not None:
            self.write(base / "gateway-token", token)

    def run_discover(self):
        with patch.object(d, "snapshot", return_value=self.snap):
            return d.discover(self.project, self.engine)

    def test_gateway_file_identifies_provider_and_auth(self):
        self.gateway()
        report = self.run_discover()
        self.assertEqual(report["errors"], [])
        self.assertEqual(len(report["http_candidates"]), 1)
        candidate = report["http_candidates"][0]
        self.assertEqual(candidate["url"], "http://127.0.0.1:22380/mcp")
        self.assertEqual(candidate["provider_hint"], "PinWright")
        self.assertTrue(candidate["derived_from_gateway_file"])
        self.assertEqual(candidate["listener_pids"], [42])
        self.assertEqual(candidate["state"], "pid_match_identity_probe_required")
        self.assertEqual(candidate["auth"],
                         {"scheme": "bearer", "token_file": str(candidate["auth"]["token_file"])})
        self.assertTrue(candidate["auth"]["token_file"].endswith("gateway-token"))
        self.assertNotIn("stale_gateway_file", candidate)

    def test_token_never_echoed(self):
        self.gateway(token="s3cret-token-value")
        dump = json.dumps(self.run_discover())
        self.assertNotIn("s3cret-token-value", dump)

    def test_gateway_file_without_listener_is_stale(self):
        self.gateway()
        self.snap["listeners"] = []
        candidate = self.run_discover()["http_candidates"][0]
        self.assertTrue(candidate["stale_gateway_file"])
        self.assertEqual(candidate["state"], "unverified")

    def test_missing_token_file_omits_auth(self):
        self.gateway(token=None)
        self.assertNotIn("auth", self.run_discover()["http_candidates"][0])

    def test_invalid_port_file_ignored(self):
        self.gateway(port="not-a-port")
        self.assertEqual(self.run_discover()["http_candidates"], [])

    def test_gateway_port_must_match_editor_pid(self):
        self.gateway()
        self.snap["listeners"][0]["OwningProcess"] = 43
        self.assertEqual(self.run_discover()["http_candidates"][0]["state"], "unverified")


if __name__ == "__main__":
    unittest.main()

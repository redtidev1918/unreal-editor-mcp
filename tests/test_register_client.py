"""Client registration tests: idempotency, backups, redaction, host detection."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import register_client as rc

TOKEN = "s3cret-token-value"
DSH_PATCH = """# patch layer
- id: ui-chat
  name: "@deepseek-ai/dsh-client-ui-chat"
  config:
    transcriptView: standard
- insert:
    - id: ue-editor-mcp
      name: "@deepseek-ai/dsh-mcp-client"
      config:
        serverName: ue
        transport: streamable-http
        url: http://127.0.0.1:8000/mcp
        failOnStartupError: false
- id: subagent-model-selection-settings
  name: "@deepseek-ai/dsh-tool-subagent/model-selection-settings"
  config:
    enabled: true
"""


class RegisterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.token_file = self.root / "gateway-token"
        self.token_file.write_text(TOKEN + "\n", encoding="utf-8")

    def args(self, **overrides):
        base = dict(client="json", config=str(self.root / "mcp_config.json"),
                    profile=None, project=None, provider="pinwright",
                    engine_minor="5.4", name=None, url="http://127.0.0.1:22380/mcp",
                    token_file=str(self.token_file), token_env=None,
                    bearer_raw=False, dry_run=False)
        base.update(overrides)
        return type("Args", (), base)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_json_create_is_idempotent_and_keeps_other_servers(self):
        config = self.root / "mcp_config.json"
        self.write(config, json.dumps({"mcpServers": {"other": {"url": "http://x/mcp"}}}))
        first = rc.run(self.args())
        self.assertTrue(first["ok"])
        self.assertEqual(first["hosts"][0]["action"], "created")
        data = json.loads(config.read_text(encoding="utf-8"))
        self.assertIn("other", data["mcpServers"])
        entry = data["mcpServers"][first["name"]]
        self.assertEqual(entry["headers"]["Authorization"], f"Bearer {TOKEN}")
        before = config.read_text(encoding="utf-8")
        second = rc.run(self.args(name=first["name"]))
        self.assertEqual(second["hosts"][0]["action"], "reused")
        self.assertEqual(config.read_text(encoding="utf-8"), before)

    def test_json_update_backs_up_previous_bytes(self):
        config = self.root / "mcp_config.json"
        name = "pinwright-54"
        self.write(config, json.dumps({"mcpServers": {name: {"url": "http://old/mcp"}}}))
        previous = config.read_text(encoding="utf-8")
        report = rc.run(self.args(name=name))
        self.assertEqual(report["hosts"][0]["action"], "updated")
        backup = Path(report["hosts"][0]["backup"])
        self.assertEqual(backup.read_text(encoding="utf-8"), previous)
        self.assertEqual(json.loads(config.read_text(encoding="utf-8"))
                         ["mcpServers"][name]["url"], "http://127.0.0.1:22380/mcp")

    def test_dsh_insert_replaces_only_target_entry(self):
        patch_file = self.root / "cordis.patch.yml"
        self.write(patch_file, DSH_PATCH)
        args = self.args(client="dsh", config=str(patch_file), name="pw54")
        report = rc.run(args)
        self.assertTrue(report["hosts"][0]["verified"], report)
        text = patch_file.read_text(encoding="utf-8")
        self.assertIn("serverName: pw54", text)
        self.assertIn(f'Authorization: "Bearer {TOKEN}"', text)
        self.assertIn("serverName: ue\n", text)
        self.assertIn("- id: subagent-model-selection-settings", text)
        once = patch_file.read_text(encoding="utf-8")
        again = rc.run(args)
        self.assertEqual(again["hosts"][0]["action"], "reused")
        self.assertEqual(patch_file.read_text(encoding="utf-8"), once)

    def test_dsh_updates_existing_entry_and_no_insert_block(self):
        patch_file = self.root / "cordis.patch.yml"
        self.write(patch_file, DSH_PATCH)
        args = self.args(client="dsh", config=str(patch_file), name="ue",
                        url="http://127.0.0.1:9999/mcp")
        report = rc.run(args)
        self.assertEqual(report["hosts"][0]["action"], "updated")
        self.assertIn("http://127.0.0.1:9999/mcp", patch_file.read_text(encoding="utf-8"))
        self.assertIn("backup", report["hosts"][0])
        bare = self.root / "bare.yml"
        self.write(bare, "- id: ui-chat\n  disabled: false\n")
        report = rc.run(self.args(client="dsh", config=str(bare), name="pw54"))
        self.assertEqual(report["hosts"][0]["action"], "created")
        text = bare.read_text(encoding="utf-8")
        self.assertTrue(text.rstrip().endswith("maxAttempts: 10"), text)
        self.assertLess(text.index("- insert:"), text.index("serverName: pw54"))

    def test_name_is_stable_per_provider_and_engine(self):
        name = rc.entry_name("PinWright", project="D:/A/B.uproject", engine_minor="5.4")
        self.assertTrue(name.startswith("pinwright-54-"))
        other = rc.entry_name("PinWright", project="D:/C/B.uproject", engine_minor="5.4")
        self.assertNotEqual(name, other)
        self.assertLessEqual(len(name), 32)
        long_name = rc.entry_name("x" * 40, project="D:/A/B.uproject")
        self.assertLessEqual(len(long_name), 32)
        with self.assertRaises(ValueError):
            rc.run(self.args(name="bad name!"))

    def test_redaction_and_dry_run(self):
        config = self.root / "none.json"
        payload = rc.run(self.args(dry_run=True, config=str(config)))
        text = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn(TOKEN, text)
        self.assertTrue(payload["dry_run"])
        self.assertFalse(config.exists())
        self.assertIn("dry-run", payload["agent_direct_call"])
        self.assertEqual(rc.redact(f"Authorization: Bearer {TOKEN}"),
                         "Authorization: Bearer <redacted>")

    def test_bom_config_and_machine_alias(self):
        config = self.root / "mcp_config.json"
        config.write_text('{"mcpServers":{}}', encoding="utf-8-sig")
        project = self.root / "Game.uproject"
        self.write(self.root / ".unreal-editor-mcp/aliases.json", json.dumps({
            "pinwright-54": rc.os.path.normcase(str(project.resolve()))}))
        with patch.object(rc, "HOME", self.root):
            result = rc.run(self.args(project=str(project)))
        self.assertTrue(result["ok"])
        self.assertEqual(result["name"], "pinwright-54")

    def test_auto_detection_and_unsupported_host(self):
        with patch.object(rc, "HOME", self.root), patch.object(rc.shutil, "which",
                                                               return_value=None):
            self.write(self.root / ".dsh/profiles/desktop/cordis.patch.yml", DSH_PATCH)
            report = rc.run(self.args(client="auto", config=None, profile=None))
            self.assertTrue(report["ok"])
            self.assertEqual([h["host"] for h in report["hosts"]], ["dsh"])
        with patch.object(rc, "HOME", self.root / "empty"), \
                patch.object(rc.shutil, "which", return_value=None):
            report = rc.run(self.args(client="auto", config=None))
            self.assertFalse(report["ok"])
            self.assertEqual(report["stage"], "detect")
        with patch.object(rc, "entry_name", return_value="codex-entry"), \
                patch.object(rc.shutil, "which", return_value=None):
            report = rc.run(self.args(client="codex", name="codex-entry"))
            self.assertEqual(report["hosts"][0]["action"], "failed")
            self.assertIn("not found", report["hosts"][0]["error"])

    def test_missing_token_sources_and_cli_exit_code(self):
        with self.assertRaises(ValueError):
            rc.bearer(str(self.root / "missing-token"))
        self.token_file.write_text("   \n", encoding="utf-8")
        with self.assertRaises(ValueError):
            rc.bearer(str(self.token_file))
        self.token_file.write_text(TOKEN, encoding="utf-8")
        with patch("sys.stdout") as out:
            code = rc.main(["--client", "json", "--config", str(self.root / "c.json"),
                            "--url", "http://127.0.0.1:1/mcp", "--json"])
        output = out.write.call_args.args[0]
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output)["ok"])


if __name__ == "__main__":
    unittest.main()

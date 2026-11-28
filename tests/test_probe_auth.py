"""Regression tests for the probe's Bearer helpers (no live gateway needed)."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def _load_probe():
    """Import probe.py with a stub MCP SDK so the helpers are testable without it."""
    stubs = {
        "mcp": types.ModuleType("mcp"),
        "mcp.client": types.ModuleType("mcp.client"),
        "mcp.client.stdio": types.ModuleType("mcp.client.stdio"),
        "mcp.client.streamable_http": types.ModuleType("mcp.client.streamable_http"),
    }
    stubs["mcp"].ClientSession = object
    stubs["mcp"].StdioServerParameters = object
    stubs["mcp.client.stdio"].stdio_client = lambda *a, **k: None
    stubs["mcp.client.streamable_http"].streamablehttp_client = lambda *a, **k: None
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("probe", None)
        import probe
    return probe


probe = _load_probe()


def args(**kw):
    base = {"bearer_token_file": None, "bearer_token_env": None, "bearer_raw": False}
    base.update(kw)
    return argparse.Namespace(**base)


class BearerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.token_file = Path(self.tmp.name) / "gateway-token"
        self.token_file.write_text("  abc123  \n", encoding="utf-8")

    def test_no_source_means_no_header(self):
        self.assertIsNone(probe.bearer_token(args()))
        self.assertIsNone(probe.http_headers(args()))

    def test_token_from_file_is_stripped(self):
        self.assertEqual(probe.bearer_token(args(bearer_token_file=str(self.token_file))), "abc123")
        self.assertEqual(probe.http_headers(args(bearer_token_file=str(self.token_file))),
                         {"Authorization": "Bearer abc123"})

    def test_token_from_env(self):
        with patch.dict(os.environ, {"PW_TEST_TOKEN": "env-token"}):
            self.assertEqual(probe.http_headers(args(bearer_token_env="PW_TEST_TOKEN")),
                             {"Authorization": "Bearer env-token"})

    def test_raw_prefix_for_gateways_that_reject_bearer(self):
        self.assertEqual(probe.http_headers(args(bearer_token_file=str(self.token_file),
                                                 bearer_raw=True)),
                         {"Authorization": "abc123"})

    def test_empty_source_refuses(self):
        self.token_file.write_text("   \n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            probe.bearer_token(args(bearer_token_file=str(self.token_file)))
        with patch.dict(os.environ, {"PW_EMPTY": ""}):
            with self.assertRaises(SystemExit):
                probe.bearer_token(args(bearer_token_env="PW_EMPTY"))

    def test_missing_env_var_refuses(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit):
                probe.bearer_token(args(bearer_token_env="PW_ABSENT"))


if __name__ == "__main__":
    unittest.main()

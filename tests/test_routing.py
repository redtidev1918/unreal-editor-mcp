"""Capability matrix integrity and version-routing regression tests."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import routing as r

MATRIX = Path(__file__).resolve().parents[1] / "capabilities.json"


class MatrixTest(unittest.TestCase):
    def setUp(self):
        self.model = r.load()

    def test_matrix_is_valid_and_complete(self):
        self.assertEqual(sorted(self.model["capabilities"]),
                         sorted(["editor", "blueprint", "animgraph", "animation-assets",
                                 "control-rig", "umg", "material", "data-table", "data-asset",
                                 "level", "pie", "runtime-pose", "build", "packaging"]))
        for provider in self.model["providers"]:
            self.assertEqual(set(provider["capabilities"]), set(self.model["capabilities"]),
                             f"{provider['id']} must declare every capability")
            self.assertTrue(provider["tested"], f"{provider['id']} needs a tested engine")

    def test_validation_rejects_bad_status_and_unknown_route(self):
        broken = json.loads(json.dumps(self.model))
        broken["providers"][0]["capabilities"]["editor"] = "totally-fine"
        with self.assertRaises(r.RoutingError):
            r.validate(broken)
        broken = json.loads(json.dumps(self.model))
        broken["routes"][0]["providers"].append("ghost-provider")
        with self.assertRaises(r.RoutingError):
            r.validate(broken)
        broken = json.loads(json.dumps(self.model))
        del broken["providers"][0]["capabilities"]["umg"]
        r.validate(broken)  # missing capability keys are legal: they default to not-tested
        self.assertEqual(r.status(broken, broken["providers"][0]["id"], "umg"), "not-tested")

    def test_engine_key_normalisation(self):
        self.assertEqual(r.engine_key("5.4.4"), "5.4")
        self.assertEqual(r.engine_key((5, 8, 4)), "5.8")
        self.assertEqual(r.engine_key({"MajorVersion": 5, "MinorVersion": 4,
                                       "PatchVersion": 4}), "5.4")
        self.assertIsNone(r.engine_key(None))
        for bad in ("five", (5,), {"MajorVersion": 5}):
            with self.assertRaises(r.RoutingError):
                r.engine_key(bad)

    def test_ue54_animgraph_routes_to_pinwright(self):
        result = r.route(self.model, "5.4.4", "animgraph")
        self.assertEqual(result["selected"], "pinwright")
        self.assertTrue(result["candidates"][0]["verified"])
        self.assertEqual(result["engine"], "5.4")

    def test_ue58_animgraph_routes_to_monolith_not_nwiro(self):
        result = r.route(self.model, "5.8.4", "animgraph")
        self.assertEqual(result["selected"], "monolith")
        self.assertNotIn("nwiro", [c["provider"] for c in result["candidates"]])
        self.assertIn("nwiro", [c["provider"] for c in result["excluded"]])
        excluded = {e["provider"]: e["status"] for e in result["excluded"]}
        self.assertEqual(excluded["nwiro"], "failed")

    def test_ue58_blueprint_and_umg_routes(self):
        self.assertEqual(r.route(self.model, "5.8.4", "blueprint")["selected"], "nwiro")
        self.assertEqual(r.route(self.model, "5.8.4", "umg")["selected"], "umgmcp")

    def test_untested_engine_never_claims_verified(self):
        result = r.route(self.model, "5.5.0", "blueprint")
        self.assertIsNone(result["selected"])
        self.assertEqual(result["unverified"][0]["provider"], "pinwright")
        self.assertIn("未在 5.5 实测", result["unverified"][0]["reason"])

    def test_failed_and_blocked_capabilities_are_excluded(self):
        self.assertEqual(r.status(self.model, "pinwright", "data-asset"), "blocked")
        self.assertEqual(r.status(self.model, "nwiro", "animgraph"), "failed")

    def test_unknown_capability_and_provider(self):
        with self.assertRaises(r.RoutingError):
            r.route(self.model, "5.4.4", "telepathy")
        with self.assertRaises(r.RoutingError):
            r.status(self.model, "ghost", "editor")

    def test_missing_or_broken_matrix_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(r.RoutingError):
                r.load(Path(tmp) / "missing.json")
            broken = Path(tmp) / "capabilities.json"
            broken.write_text("{not json", encoding="utf-8")
            with self.assertRaises(r.RoutingError):
                r.load(broken)


if __name__ == "__main__":
    unittest.main()

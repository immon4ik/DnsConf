import tempfile
import json
import unittest
from pathlib import Path

from generate_stream_router_config import parse_domains, render_config


class StreamRouterTests(unittest.TestCase):
    def test_numeric_hosts_are_not_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "hosts"
            path.write_text("1.2.3.4 example.com\n1.2.3.4 147.45.78.109\n")
            self.assertEqual(parse_domains(path, "1.2.3.4"), ["example.com"])

    def test_ams_rejects_unknown_preserves_webproxy(self):
        config = render_config("ams", ["example.com"], 443, 9443, "127.0.0.1", "default_relay", "127.0.0.1:9443", {
            "reject_unknown": True, "routes": {"harbor.se.imm4.ru": "127.0.0.1:9444"},
        })
        self.assertIn("default reject_backend;", config)
        self.assertIn("example.com relay_backend;", config)
        self.assertIn("harbor.se.imm4.ru 127.0.0.1:9444;", config)
        self.assertIn('return "";', config)

    def test_other_node_default_is_preserved(self):
        config = render_config("cms", [], 443, 9443, "127.0.0.1", "vless", "127.0.0.1:8443")
        self.assertIn("default vless;", config)
        self.assertNotIn("reject_backend", config)
        self.assertNotIn("19443", config)

    def test_checked_in_node_policies(self):
        policies = json.loads((Path(__file__).resolve().parents[1] / "config/stream-router-overrides.json").read_text())
        for node in ["ams", "pms"]:
            config = render_config(node, ["allowed.example"], 443, 9443, "127.0.0.1", "default_relay", "127.0.0.1:9443", policies[node])
            self.assertIn("default reject_backend;", config)
            self.assertIn("allowed.example relay_backend;", config)
            self.assertIn('    "" reject_backend;', config)
            self.assertIn("    ~^[0-9.]+$ reject_backend;", config)

    def test_invalid_extra_route_is_rejected(self):
        with self.assertRaises(ValueError):
            render_config("ams", [], 443, 9443, "127.0.0.1", "default_relay", "127.0.0.1:9443", {
                "routes": {"valid.example": "127.0.0.1:9444; injected"},
            })

    def test_pms_preserves_access_gate_and_matches_plain_sni(self):
        config = render_config("pms", ["api.openai.com"], 443, 9443, "127.0.0.1", "default_relay", "127.0.0.1:9443", {
            "reject_unknown": True,
            "access_gate": {
                "default": 1, "addresses": {"94.102.125.105": 1},
                "hosts": ["anchor.immon4ik.pro", "harbor.nl.imm4.ru"],
                "upstream": "127.0.0.1:9444", "denied_upstream": "127.0.0.1:65535",
            },
        })
        self.assertIn("map $ssl_preread_server_name $sni_backend {", config)
        self.assertIn("default $sni_backend;", config)
        self.assertIn("api.openai.com relay_backend;", config)
        self.assertIn("anchor.immon4ik.pro:1 antigravity_anchor_backend;", config)
        self.assertIn("harbor.nl.imm4.ru:0 antigravity_anchor_blackhole_backend;", config)
        self.assertIn("default reject_backend;", config)


if __name__ == "__main__":
    unittest.main()

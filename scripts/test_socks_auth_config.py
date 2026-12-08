import importlib.util
import unittest
from pathlib import Path


INSTALLER = Path(__file__).resolve().parents[1] / "relay/tor-socks-auth/install.py"
spec = importlib.util.spec_from_file_location("socks_auth_install", INSTALLER)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class SocksAuthTests(unittest.TestCase):
    def test_public_frontend_requires_auth_and_forwards_to_private_tor(self):
        credential = {"username": "test-user", "password": "dummy-for-test-only"}
        config = installer.make_config("2.26.102.115:9557", "127.0.0.1:9557", credential)
        service = config["services"][0]
        self.assertEqual(service["addr"], "2.26.102.115:9557")
        self.assertEqual(service["handler"]["auth"], credential)
        self.assertEqual(service["handler"]["type"], "socks5")
        self.assertEqual(service["handler"]["chain"], config["chains"][0]["name"])
        node = config["chains"][0]["hops"][0]["nodes"][0]
        self.assertEqual(node["addr"], "127.0.0.1:9557")
        self.assertEqual(node["connector"]["type"], "socks5")
        self.assertEqual(config["log"]["level"], "warn")


if __name__ == "__main__":
    unittest.main()

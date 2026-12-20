import http.client
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from velvet_communications.pairing_host import PairingBench


class BenchTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.folder = Path(root.name)
        cert, key = self.folder / "cert", self.folder / "key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=localhost", "-addext",
                        "subjectAltName=IP:127.0.0.1", "-out", str(cert), "-keyout",
                        str(key)], check=True, stderr=subprocess.DEVNULL)
        self.context = ssl.create_default_context(cafile=str(cert))
        self.cert = cert
        self.key = key

    def start(self, role):
        self.server = PairingBench(("127.0.0.1", 0), self.folder, role, self.cert, self.key)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)
        return self.server.registry

    def post(self, path, data, content_type="text/plain"):
        conn = http.client.HTTPSConnection(*self.server.server_address,
                                           context=self.context, timeout=5)
        try:
            conn.request("POST", "/v1/pair/" + path, data, {"Content-Type": content_type})
            response = conn.getresponse()
            return response.status, response.read().decode()
        finally:
            conn.close()

    def test_both_hosts(self):
        for role in ("founder", "home"):
            registry = self.start(role)
            code = registry.invite()
            route = role + "/redeem"
            status = role + "/status"
            result, pair = self.post(route, code)
            self.assertEqual(result, 200)
            self.assertEqual(len(pair), 97)
            self.assertEqual(self.post(route, code), (403, ""))
            self.assertEqual(self.post(status, pair), (200, "denied"))
            device = pair.split("|")[0]
            registry.approve_status(device)
            self.assertEqual(self.post(status, pair), (200, "approved"))
            if role == "founder":
                other = pair
            else:
                self.assertEqual(self.post(status, other), (200, "denied"))
            registry.revoke(device)
            self.assertEqual(self.post(status, pair), (200, "denied"))

    def test_remote_admin_and_wrong_route(self):
        registry = self.start("home")
        code = registry.invite()
        for path in ("home/approve", "home/revoke", "home/invite", "home/list",
                     "founder/redeem", "home/redeem?x", "home/control"):
            self.assertEqual(self.post(path, code), (400, ""))
        self.assertEqual(self.post("home/redeem", code, "application/json"), (400, ""))
        self.assertEqual(self.post("home/redeem", code + "0"), (400, ""))
        self.assertEqual(self.post("home/redeem", "!" * 64), (400, ""))
        self.assertEqual(self.post("home/redeem", code)[0], 200)

    def test_untrusted_tls(self):
        registry = self.start("founder")
        self.context = ssl.create_default_context()
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.post("founder/redeem", registry.invite())
        self.assertFalse(registry.devices())

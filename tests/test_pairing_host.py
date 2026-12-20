import http.client
import ssl
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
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

    def start(self, role, directory=None, **options):
        self.server = PairingBench(("127.0.0.1", 0), directory or self.folder, role, self.cert, self.key, **options)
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

    def test_snapshot_requires_both_gates_and_fresh_approval(self):
        reg = self.start("founder")
        _, pair = self.post("founder/redeem", reg.invite())
        device = pair.split("|")[0]
        route = "founder/snapshot"
        with patch("velvet_communications.pairing_host.snapshot") as read:
            self.assertEqual(self.post(route, pair), (400, ""))
            self.server.readers = frozenset([device])
            self.assertEqual(self.post(route, pair), (403, ""))
            reg.approve_status(device)
            _, other = self.post("founder/redeem", reg.invite())
            reg.approve_status(other.split("|")[0])
            self.assertEqual(self.post(route, other), (403, ""))
            read.assert_not_called()
            read.return_value = b"founder-v1|12345|66|45"
            self.assertEqual(self.post(route, pair), (200, "founder-v1|12345|66|45"))
            read.side_effect = RuntimeError("private information")
            self.assertEqual(self.post(route, pair), (503, ""))
            def revoke_during_read():
                reg.revoke(device)
                return b"founder-v1|1|2|3"
            read.side_effect = revoke_during_read
            self.assertEqual(self.post(route, pair), (403, ""))
            self.assertEqual(self.post(route, pair), (403, ""))
            self.assertEqual(read.call_count, 3)

    def test_no_home_or_wildcard_reader(self):
        for role, reader in [("home", "a" * 32), ("founder", "*")]:
            with self.assertRaises(ValueError):
                PairingBench(("127.0.0.1", 0), self.folder, role, self.cert, self.key,
                             readers=[reader])

    def test_independent_servers_and_restart(self):
        first = self.start("home", self.folder / "one")
        first_id = first.server_id()
        route = "server/" + first_id + "/"
        invite = first.invite()
        wrong = "server/" + "x" * 32 + "/redeem"
        self.assertEqual(self.post(wrong, invite), (400, ""))
        code, key = self.post(route + "redeem", invite)
        self.assertEqual(code, 200)
        first.approve_status(key[:32])
        self.assertEqual(self.post(route + "profile", key), (400, ""))
        self.start("home", self.folder / "one", profile_readers=[key[:32]],
                   offers=["jobs", "storage", "jobs"])
        self.assertEqual(self.server.server_id, first_id)
        self.assertEqual(self.post(route + "profile", key),
                         (200, "server-v1|" + first_id + "|storage,jobs"))
        _, other = self.post(route + "redeem", first.invite())
        first.approve_status(other[:32])
        self.assertEqual(self.post(route + "profile", other), (403, ""))
        self.assertEqual(self.post(route + "jobs", key), (400, ""))
        self.assertEqual(self.post("home/profile", key), (400, ""))
        first_server = self.server
        second = self.start("home", self.folder / "two")
        self.assertNotEqual(second.server_id(), first_id)
        self.assertEqual(self.post(route + "status", key), (400, ""))
        route2 = "server/" + second.server_id() + "/"
        self.assertEqual(self.post(route2 + "status", key), (200, "denied"))
        _, key2 = self.post(route2 + "redeem", second.invite())
        second.approve_status(key2[:32])
        first.revoke(key[:32])
        self.assertEqual(self.post(route2 + "status", key2), (200, "approved"))
        self.server = first_server
        self.assertEqual(self.post(route + "profile", key), (403, ""))

    def test_profile_limits(self):
        for role, readers, offers in [("founder", ["a" * 32], []),
                                      ("home", ["*"], []), ("home", [], ["unlock"])]:
            with self.assertRaises(ValueError):
                PairingBench(("127.0.0.1", 0), self.folder, role, self.cert, self.key,
                             profile_readers=readers, offers=offers)

    def test_handoff_over_tls(self):
        import base64
        import secrets
        reg = self.start("home")
        prefix = "server/" + reg.server_id() + "/"
        a, b, c = [self.post(prefix + "redeem", reg.invite())[1] for _ in range(3)]
        for key in (a, b, c):
            reg.approve_status(key[:32])
        data = base64.b64encode(secrets.token_bytes(128)).decode()
        body = a + "|" + b[:32] + "|" + data
        self.assertEqual(self.post(prefix + "send", body)[0], 400)
        self.start("home", handoffs=[a[:32] + ":" + b[:32]])
        self.assertEqual(self.post(prefix + "send", body), (200, "queued"))
        self.assertEqual(self.post(prefix + "send", body)[0], 409)
        self.assertEqual(self.post(prefix + "take", c)[0], 403)
        self.assertEqual(self.post(prefix + "take", b[:33] + c[33:])[0], 403)
        self.assertEqual(self.post(prefix + "take", b), (200, a[:32] + "|" + data))
        self.assertEqual(self.post(prefix + "take", b)[0], 403)
        self.assertEqual(self.post(prefix + "send", b + "|" + a[:32] + "|" + data)[0], 403)
        self.assertEqual(self.post(prefix + "send", body)[0], 200)
        reg.revoke(a[:32])
        self.assertEqual(self.post(prefix + "take", b)[0], 403)
        self.assertNotIn(data, repr(reg.receipts()))
        self.assertNotIn(data.encode(), (self.folder / "home.sqlite3").read_bytes())

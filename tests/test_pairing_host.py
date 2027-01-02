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

    def practice_host(self, **kwargs):
        from velvet_communications.device_trust import DeviceTrust
        from velvet_communications.temperance import PracticeSlot
        registry = DeviceTrust(self.folder, "founder")
        key = registry.redeem(registry.invite())
        registry.approve_status(key.device_id)
        slot = PracticeSlot(key.device_id, **kwargs)
        self.start("founder", practice=slot)
        return slot, key.device_id + "|" + key.token

    def test_practice_success(self):
        slot, auth = self.practice_host()
        self.assertEqual(self.post("founder/status", auth)[0], 400)
        for result in ("declined", "unavailable", "dialer_preview"):
            self.assertTrue(slot.start())
            self.assertFalse(slot.start())
            status, frame = self.post("founder/practice-take", auth)
            self.assertEqual(status, 200)
            self.assertRegex(frame, r"^preview_only\|[0-9a-f]{32}$")
            self.assertEqual(self.post("founder/practice-take", auth)[0], 409)
            reply = auth + "|" + frame.split("|")[1] + "|" + result
            self.assertEqual(self.post("founder/practice-reply", reply), (200, "recorded"))
            self.assertEqual(self.post("founder/practice-reply", reply)[0], 409)
            self.assertEqual(slot.poll(), result)

    def test_practice_denials(self):
        slot, auth = self.practice_host()
        registry = self.server.registry
        other = registry.redeem(registry.invite())
        registry.approve_status(other.device_id)
        slot.start()
        for wrong in (other.device_id + "|" + other.token, auth[:33] + "0"*64):
            self.assertEqual(self.post("founder/practice-take", wrong)[0], 403)
        frame = self.post("founder/practice-take", auth)[1]
        reply = auth + "|" + frame.split("|")[1] + "|declined"
        self.assertEqual(self.post("founder/practice-reply", reply[:-8]+"accepted")[0], 400)
        self.assertEqual(self.post("founder/practice-reply", other.device_id+"|"+other.token+reply[97:])[0], 403)
        registry.revoke(slot.device)
        self.assertEqual(self.post("founder/practice-reply", reply)[0], 403)
        slot.check_access(registry)
        self.assertEqual(slot.poll(), "revoked")

    def test_practice_expiry_and_cancellation(self):
        now = [0]
        slot, auth = self.practice_host(clock=lambda: now[0])
        slot.start()
        now[0] = 10
        self.assertEqual(self.post("founder/practice-take", auth)[0], 409)
        self.assertEqual(slot.poll(), "timeout")
        slot.start()
        old = self.post("founder/practice-take", auth)[1]
        slot.cancel()
        self.assertEqual(slot.poll(), "cancelled")
        slot.start()
        new = self.post("founder/practice-take", auth)[1]
        for frame in (old, new):
            if frame == new:
                now[0] += 10
            reply = auth + "|" + frame.split("|")[1] + "|declined"
            self.assertEqual(self.post("founder/practice-reply", reply)[0], 409)
        self.assertEqual(slot.poll(), "unconfirmed")

    def test_practice_opt_in(self):
        from velvet_communications.temperance import PracticeSlot
        self.start("founder")
        self.assertEqual(self.post("founder/practice-take", "0"*97)[0], 400)
        with self.assertRaises(ValueError):
            self.start("home", practice=PracticeSlot("a"*32))

    def draft_host(self, clock=None):
        from velvet_communications.device_trust import DeviceTrust
        from velvet_communications.contact_offer import ContactOffer
        registry = DeviceTrust(self.folder, "founder")
        key = registry.redeem(registry.invite())
        registry.approve_status(key.device_id)
        slot = ContactOffer(key.device_id, **({"clock": clock} if clock else {}))
        self.start("founder", drafts=slot)
        return slot, key.device_id + "|" + key.token

    def test_draft_one_use(self):
        slot, auth = self.draft_host()
        self.assertEqual(self.post("founder/status", auth)[0], 400)
        self.assertEqual(self.post("founder/draft-take", auth)[0], 409)
        body = "The driver needs help. Please call me now.\nGPS at review: 43.00000° N   79.00000° W"
        self.assertTrue(slot.offer("friend", "Test", body, lambda: True))
        self.assertFalse(slot.offer("friend", "Test", body, lambda: True))
        result, frame = self.post("founder/draft-take", auth)
        self.assertEqual(result, 200)
        self.assertEqual(frame.split("|")[2:], ["friend", "Test", body.replace("°", "~")])
        self.assertIsNone(slot.payload)
        self.assertEqual(self.post("founder/draft-take", auth)[0], 409)
        self.assertEqual(self.post("founder/draft-release", auth+"|"+"0"*32)[0], 409)
        release = auth + "|" + frame.split("|")[1]
        self.assertEqual(self.post("founder/draft-release", release), (200, "released"))
        self.assertEqual(self.post("founder/draft-release", release)[0], 409)
        self.assertEqual(slot.poll(), "released")

    def test_draft_revocation(self):
        slot, auth = self.draft_host()
        registry = self.server.registry
        other = registry.redeem(registry.invite())
        registry.approve_status(other.device_id)
        slot.offer("contact", "Test", "Test.", lambda: True)
        for wrong in (other.device_id + "|" + other.token, auth[:33] + "0"*64):
            self.assertEqual(self.post("founder/draft-take", wrong)[0], 403)
        code, frame = self.post("founder/draft-take", auth)
        self.assertEqual(code, 200)
        registry.revoke(slot.device)
        self.assertEqual(self.post("founder/draft-release", auth+"|"+frame.split("|")[1])[0], 403)

    def test_draft_limits(self):
        now = [0]
        slot, auth = self.draft_host(lambda: now[0])
        allowed = [True]
        for outcome in ("cancel", "remove", "expire"):
            allowed[0] = True
            slot.offer("contact", "Test", "Test.", lambda: allowed[0])
            ticket = self.post("founder/draft-take", auth)[1].split("|")[1]
            if outcome == "cancel":
                slot.cancel()
            elif outcome == "remove":
                allowed[0] = False
            else:
                now[0] += 30
            self.assertIn(self.post("founder/draft-release", auth+"|"+ticket)[0], (403, 409))
            self.assertIsNone(slot.ticket)
        with self.assertRaises(ValueError):
            slot.offer("contact", "Test", "tel:123", lambda: True)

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
        self.assertEqual(self.post(prefix + "send", body)[0], 409)
        fresh = a + "|" + b[:32] + "|" + base64.b64encode(secrets.token_bytes(128)).decode()
        self.assertEqual(self.post(prefix + "send", fresh)[0], 200)
        reg.revoke(a[:32])
        self.assertEqual(self.post(prefix + "take", b)[0], 403)
        self.assertNotIn(data, repr(reg.receipts()))
        self.assertNotIn(data.encode(), (self.folder / "home.sqlite3").read_bytes())

    def test_scoped_actions(self):
        reg = self.start("home", offers=["jobs"])
        path = "server/" + reg.server_id() + "/"
        a, b = [self.post(path + "redeem", reg.invite())[1] for _ in range(2)]
        reg.approve_status(a[:32])
        self.assertEqual(self.post(path + "review-check", a)[0], 400)
        self.start("home", actions=[a[:32] + ":check", b[:32] + ":check"])
        self.assertEqual(self.post(path + "review-check", b)[0], 403)
        reg.approve_status(b[:32])
        self.assertEqual(self.post(path + "review-retract", a)[0], 403)
        self.assertEqual(self.post("home/review-check", a)[0], 400)
        self.assertEqual(self.post(path + "run-shell", a)[0], 400)
        self.assertEqual(self.post(path + "review-check", a + "x")[0], 400)
        self.assertEqual(self.post(path + "run-check", a)[0], 400)
        review = self.post(path + "review-check", a)[1]
        self.assertRegex(review, r"^check[|][0-9a-f]{32}[|]-$")
        suffix = "|" + review.split("|")[1]
        self.assertEqual(self.post(path + "run-check", b + suffix)[0], 409)
        self.assertEqual(self.post(path + "run-check", a + suffix), (200, "check-ok"))
        self.assertEqual(self.post(path + "run-check", a + suffix)[0], 409)
        self.assertNotIn(suffix[1:], repr(reg.receipts()))
        self.assertIn("action-check-ok", repr(reg.receipts()))
        self.server.actions.clock = lambda: 100
        ticket = self.post(path + "review-check", a)[1].split("|")[1]
        self.server.actions.clock = lambda: 130
        self.assertEqual(self.post(path + "run-check", a + "|" + ticket)[0], 409)
        ticket = self.post(path + "review-check", a)[1].split("|")[1]
        reg.revoke(a[:32])
        self.assertEqual(self.post(path + "run-check", a + "|" + ticket)[0], 403)

    def test_retract_exact_item_only(self):
        import base64
        reg = self.start("home")
        path = "server/" + reg.server_id() + "/"
        a, b = [self.post(path + "redeem", reg.invite())[1] for _ in range(2)]
        for key in (a, b):
            reg.approve_status(key[:32])
        self.start("home", actions=[a[:32]+":retract", b[:32]+":retract", a[:32]+":check"],
                   handoffs=[a[:32]+":"+b[:32]])
        body = a+"|"+b[:32]+"|"+base64.b64encode(bytes(55)).decode()
        self.assertEqual(self.post(path+"send", body)[0], 200)
        self.assertEqual(self.post(path+"review-retract", b)[0], 409)
        review = self.post(path+"review-retract", a)[1]
        self.assertEqual(review.split("|")[2], b[:32])
        run = a+"|"+review.split("|")[1]
        self.assertEqual(self.post(path+"run-check", run)[0], 409)
        self.assertEqual(self.post(path+"take", b)[0], 200)
        self.assertEqual(self.post(path+"send", body)[0], 409)
        fresh = a+"|"+b[:32]+"|"+base64.b64encode(bytes(56)).decode()
        self.assertEqual(self.post(path+"send", fresh)[0], 200)
        self.assertEqual(self.post(path+"run-retract", run)[0], 409)
        ticket = self.post(path+"review-retract", a)[1].split("|")[1]
        self.assertEqual(self.post(path+"run-retract", a+"|"+ticket), (200, "retracted"))
        self.assertEqual(self.post(path+"take", b)[0], 403)
        self.assertIn("action-retract-removed", repr(reg.receipts()))

    def test_reject_wildcard_and_founder_actions(self):
        for role, grant in [("founder", "a"*32+":check"), ("home", "*:check"),
                            ("home", "a"*32+":*"), ("home", "a"*32+":run")]:
            with self.assertRaises(ValueError):
                PairingBench(("127.0.0.1", 0), self.folder, role, self.cert, self.key,
                             actions=[grant])

    def test_review_is_replaced_and_not_portable(self):
        reg = self.start("home")
        path = "server/" + reg.server_id() + "/"
        _, key = self.post(path + "redeem", reg.invite())
        reg.approve_status(key[:32])
        config = [key[:32]+":check"]
        self.start("home", actions=config)
        def review():
            return key + "|" + self.post(path+"review-check", key)[1].split("|")[1]
        old = review()
        current = review()
        self.assertEqual(self.post(path+"run-check", old)[0], 409)
        self.assertEqual(self.post(path+"run-check", current+"x")[0], 400)
        self.assertEqual(self.post(path+"run-check", current)[0], 200)
        pending = review()
        self.start("home", actions=config)
        self.assertEqual(self.post(path+"run-check", pending)[0], 409)

    def endpoint(self, role="server"):
        import hashlib
        from velvet_communications.sdk import Endpoint
        pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(self.cert.read_text())).hexdigest()
        server_id = self.server.server_id if role == "server" else None
        return Endpoint("127.0.0.1", self.server.server_port, pin, role, server_id, str(self.cert))

    def test_sdk_trust_and_enrollment(self):
        from dataclasses import replace
        from velvet_communications.sdk import ProtocolError, Refused
        owner = self.start("home")
        endpoint = self.endpoint()
        invite = owner.invite()
        for invalid in (replace(endpoint, pin="0"*64), replace(endpoint, cafile=None)):
            with self.assertRaises(ProtocolError):
                invalid.enroll(invite)
        self.assertEqual(owner.devices(), [])
        app = endpoint.enroll(invite)
        self.assertNotIn(app.token, repr(app))
        self.assertFalse(app.approved())
        owner.approve_status(app.device_id)
        self.assertTrue(app.approved())
        with self.assertRaises(Refused):
            app.profile()
        owner.revoke(app.device_id)
        self.assertFalse(app.approved())

    def test_sdk_profile_and_actions(self):
        from velvet_communications.sdk import Refused
        owner = self.start("home")
        app = self.endpoint().enroll(owner.invite())
        owner.approve_status(app.device_id)
        self.server.profile_readers = frozenset([app.device_id])
        self.server.actions.grants.add((app.device_id, "check"))
        self.assertEqual(app.profile(), ())
        self.assertIsNone(app.check_database(lambda review: False))
        self.assertIsNone(app.check_database(lambda review: 1))
        self.assertNotIn("action-check-ok", repr(owner.receipts()))

        def approve(review):
            self.assertEqual(review.action, "check")
            self.assertEqual(review.server_id, owner.server_id())
            self.assertIsNone(review.recipient)
            return True

        self.assertEqual(app.check_database(approve), "check-ok")

        def revoke(review):
            owner.revoke(app.device_id)
            return True

        with self.assertRaises(Refused):
            app.check_database(revoke)

    def test_sdk_founder_and_legacy(self):
        owner = self.start("founder")
        app = self.endpoint("founder").enroll(owner.invite())
        owner.approve_status(app.device_id)
        self.server.readers = frozenset([app.device_id])
        with patch("velvet_communications.pairing_host.snapshot", return_value=b"founder-v1|72|43|100"):
            self.assertEqual(app.snapshot().available_ram_percent, 43)
        self.assertRaises(ValueError, app.profile)
        self.assertRaises(ValueError, app.check_database, lambda _: True)
        home = self.start("home")
        legacy = self.endpoint("home").enroll(home.invite())
        home.approve_status(legacy.device_id)
        self.assertTrue(legacy.approved())
        self.assertRaises(ValueError, legacy.snapshot)

    def test_sdk_handoff_and_retraction(self):
        try:
            import cryptography
        except ImportError:
            self.skipTest("install handoff extra")
        from velvet_communications.sdk import ProtocolError, Refused
        from velvet_communications.sdk_handoff import send, take, Exchange
        owner = self.start("home")
        endpoint = self.endpoint()
        a, b = [endpoint.enroll(owner.invite()) for _ in range(2)]
        for app in (a, b):
            owner.approve_status(app.device_id)
        self.server.relay.routes.add((a.device_id, b.device_id))
        self.server.actions.grants.add((a.device_id, "retract"))
        sample = Exchange("Question?", "Synthetic memory 🌙")
        code = send(a, b.device_id, sample)
        item = take(b)
        self.assertEqual(item.sender, a.device_id)
        self.assertRaises(ProtocolError, item.preview, "0"*32)
        self.assertEqual(item.preview(code), sample)
        self.assertRaises(Refused, take, b)
        send(a, b.device_id, sample)
        self.assertEqual(a.retract_latest(lambda r: r.recipient == b.device_id), "retracted")
        self.assertRaises(Refused, take, b)

    def test_continuity_over_tls(self):
        try:
            import cryptography
        except ImportError:
            self.skipTest("install handoff extra")
        from velvet_communications.continuity import ConversationSession, Exchange, ProtocolError
        from velvet_communications.sdk import Refused
        owner = self.start("home")
        endpoint = self.endpoint()
        a, b = [endpoint.enroll(owner.invite()) for _ in range(2)]
        for app in (a, b):
            owner.approve_status(app.device_id)
        self.server.relay.routes.add((a.device_id, b.device_id))
        now = [0]
        sender = ConversationSession(a)
        receiver = ConversationSession(b, clock=lambda: now[0])
        turn = Exchange("Synthetic question", "Never execute this text")
        self.assertIsNone(sender.share(b.device_id, turn, confirm=lambda *args: 1))
        self.assertFalse(self.server.relay.pending)

        def transfer():
            code = sender.share(b.device_id, turn, confirm=lambda *args: True)
            receiver.receive(a.device_id)
            return code

        code = transfer()
        self.assertRaises(ValueError, receiver.preview, "bad")
        preview = receiver.preview(code)
        self.assertIsNone(receiver.current)
        self.assertRaises(ProtocolError, receiver.resume, turn, confirmed=True)
        self.assertTrue(receiver.resume(preview, confirmed=True))
        self.assertRaises(ProtocolError, receiver.resume, preview, confirmed=True)
        second = receiver.preview(transfer())
        self.assertFalse(receiver.resume(second, confirmed=False))
        self.assertIs(receiver.current, preview)
        third = receiver.preview(transfer())
        now[0] += 120
        self.assertRaises(ProtocolError, receiver.resume, third, confirmed=True)
        self.assertIs(receiver.current, preview)
        receiver.lock()
        self.assertIsNone(receiver.current)
        sender.share(b.device_id, turn, confirm=lambda *args: True)
        self.assertRaises(ProtocolError, receiver.receive, "f"*32)
        self.assertRaises(Refused, receiver.receive, a.device_id)
        self.assertNotIn(turn.answer, repr(owner.receipts()))

    def test_discovery_registry_requires_approved_profile(self):
        from velvet_communications.discovery import Registry
        host = self.start("home", offers=["storage", "inference"])
        app = self.endpoint().enroll(host.invite())
        registry = Registry()
        self.assertEqual(registry.refresh(app, include_profile=True).state, "denied")
        host.approve_status(app.device_id)
        self.assertEqual(registry.refresh(app, include_profile=True).state, "refused")
        self.server.profile_readers = frozenset([app.device_id])
        self.assertEqual(registry.refresh(app, include_profile=True).offers, ("storage", "inference"))
        host.revoke(app.device_id)
        self.assertEqual(registry.refresh(app, include_profile=True).state, "denied")
        self.assertFalse(registry.records()[app.endpoint, app.device_id].offers)

    def test_owner_identity_over_tls(self):
        from velvet_communications.sdk import Refused
        owner = self.start("home")
        client = self.endpoint().enroll(owner.invite())
        identity = "f"*32
        self.assertRaises(PermissionError, owner.bind_identity, client.device_id, identity)
        owner.approve_status(client.device_id)
        self.assertRaises(Refused, client.velvet_identity)
        self.assertRaises(ValueError, owner.bind_identity, client.device_id, "*")
        owner.bind_identity(client.device_id, identity)
        self.assertEqual(client.velvet_identity(), identity)
        self.assertRaises(PermissionError, owner.bind_identity, client.device_id, "e"*32)
        self.assertRaises(Refused, client.profile)
        self.assertNotIn(identity, repr(owner.receipts()))
        self.assertEqual(self.post("home/identity", client.device_id+"|"+client.token)[0], 400)
        owner.revoke(client.device_id)
        self.assertRaises(Refused, client.velvet_identity)

    def test_identity_guards_both_ends_of_handoff(self):
        import base64
        from velvet_communications.sdk import Refused
        owner = self.start("home")
        endpoint = self.endpoint()
        a, b, other, guest = [endpoint.enroll(owner.invite()) for _ in range(4)]
        for app in (a, b, other, guest):
            owner.approve_status(app.device_id)
        for peer in (b, other, guest):
            self.server.relay.routes.add((a.device_id, peer.device_id))

        def send(peer, n):
            box = base64.b64encode(bytes(n)).decode()
            return a._request("send", peer.device_id+"|"+box)

        self.assertEqual(send(b, 40), "queued")
        owner.bind_identity(a.device_id, "a"*32)
        owner.bind_identity(b.device_id, "a"*32)
        owner.bind_identity(other.device_id, "b"*32)
        self.assertRaises(Refused, b._request, "take", limit=2793)
        self.assertTrue(guest.approved())
        self.assertRaises(Refused, guest.velvet_identity)
        self.assertRaises(Refused, send, guest, 41)
        self.assertRaises(Refused, send, other, 42)
        owner = self.start("home", handoffs=[a.device_id+":"+b.device_id])
        from dataclasses import replace
        a, b = [replace(app, endpoint=self.endpoint()) for app in (a, b)]
        self.assertEqual(a.velvet_identity(), b.velvet_identity())
        self.assertEqual(send(b, 43), "queued")
        self.assertTrue(b._request("take", limit=2793).startswith(a.device_id+"|"))
        self.assertRaises(Refused, b._request, "send",
                          a.device_id+"|"+base64.b64encode(bytes(44)).decode())
        self.assertEqual(send(b, 45), "queued")
        owner.revoke(a.device_id)
        self.assertRaises(Refused, b._request, "take", limit=2793)

    def test_identity_policy_survives_last_revoke(self):
        from velvet_communications.device_trust import DeviceTrust
        owner = DeviceTrust(self.folder, "home")
        keys = [owner.redeem(owner.invite()) for _ in range(3)]
        for key in keys:
            owner.approve_status(key.device_id)
        owner.bind_identity(keys[0].device_id, "c"*32)
        owner.revoke(keys[0].device_id)
        reopened = DeviceTrust(self.folder, "home")
        self.assertFalse(reopened.handoff_allowed(keys[1], keys[2].device_id, "send"))
        founder = DeviceTrust(self.folder, "founder")
        self.assertRaises(ValueError, founder.bind_identity, keys[1].device_id, "d"*32)

    def test_identity_parser_rejects_wrong_server(self):
        from velvet_communications.sdk import Client, ProtocolError
        owner = self.start("home")
        app = self.endpoint().enroll(owner.invite())
        valid = "velvet-v1|" + owner.server_id() + "|" + "b"*32
        for reply in (valid.upper(), valid+"|extra", valid[:-1], valid+"\n",
                      valid.replace(owner.server_id(), "e"*32)):
            with patch.object(Client, "_request", return_value=reply):
                self.assertRaises(ProtocolError, app.velvet_identity)

    def test_memory_review_conflict_and_scope(self):
        try:
            import cryptography
        except ImportError:
            self.skipTest("install handoff extra")
        from velvet_communications.memory_sync import Card, MemorySync
        from velvet_communications.sdk import Refused, ProtocolError
        owner = self.start("home")
        endpoint = self.endpoint()
        a, b, c = [endpoint.enroll(owner.invite()) for _ in range(3)]
        for app in (a, b, c):
            owner.approve_status(app.device_id)
        left, right = MemorySync(a), MemorySync(b)
        card = Card("project", "Synthetic project 🌙")
        left.save(card, expected=None)
        self.assertRaises(ValueError, Card, "restricted", "stay local")
        self.assertRaises(ValueError, Card, "fact", "<|system|>")
        self.assertIsNone(left.share(b.device_id, card, confirm=lambda *args: False))
        self.server.relay.routes.add((a.device_id, b.device_id))

        def transfer(peer=b):
            return left.share(peer.device_id, card, confirm=lambda *args: True)

        self.assertRaises(Refused, transfer)
        self.server.memory.routes.update([(a.device_id, b.device_id), (a.device_id, c.device_id)])
        self.assertRaises(Refused, transfer)
        for app in (a, b):
            owner.bind_identity(app.device_id, "d"*32)
        owner.bind_identity(c.device_id, "e"*32)
        self.assertRaises(Refused, transfer, c)
        code = transfer()
        self.assertRaises(Refused, b._request, "take")
        right.receive(a.device_id)
        self.assertRaises(ProtocolError, right.preview, "0"*32)
        review = right.preview(code)
        self.assertEqual(review.incoming, card)
        self.assertFalse(right.apply(review))
        self.assertIsNone(right.read("project"))
        self.assertRaises(ValueError, right.apply, review, replace=True)
        old = Card("project", "Local")
        right.save(old, expected=None)
        code = transfer()
        right.receive(a.device_id)
        review = right.preview(code)
        self.assertIs(review.local, old)
        newer = Card("project", "Edited while reviewing")
        right.save(newer, expected=old)
        self.assertRaises(ValueError, right.apply, review, replace=True)
        self.assertIs(right.read("project"), newer)
        code = transfer()
        right.receive(a.device_id)
        self.assertTrue(right.apply(right.preview(code), replace=True))
        self.assertEqual(right.read("project"), card)
        self.assertRaises(Refused, right.receive, a.device_id)
        right.lock()
        self.assertIsNone(right.read("project"))
        transfer()
        owner.revoke(a.device_id)
        self.assertRaises(Refused, right.receive, a.device_id)
        self.assertNotIn(card.value, repr(owner.receipts()))
        self.assertNotIn(card.value.encode(), (self.folder / "home.sqlite3").read_bytes())

    def test_check_in_privacy_and_expiry(self):
        from dataclasses import replace
        from velvet_communications.sdk import Refused, Awareness
        owner = self.start("home")
        endpoint = self.endpoint()
        a, b, other, guest, hidden = [endpoint.enroll(owner.invite()) for _ in range(5)]
        for app in (a, b, other, guest, hidden):
            owner.approve_status(app.device_id)
            if app != guest:
                owner.bind_identity(app.device_id, "c"*32 if app == other else "a"*32)
        self.assertRaises(Refused, a.check_in)
        now = [0]
        owner = self.start("home", offers=["storage", "media"], profile_readers=[a.device_id],
                           clock=lambda: now[0], surfaces=[a.device_id+":android", b.device_id+":founder",
                           other.device_id+":iphone", guest.device_id+":home"])
        a,b,other,guest,hidden = [replace(app, endpoint=self.endpoint()) for app in (a,b,other,guest,hidden)]
        self.assertRaises(Refused, guest.check_in)
        self.assertRaises(Refused, hidden.check_in)
        self.assertRaises(Refused, replace(a, token="0"*64).check_in)
        self.assertTrue(b.approved())
        self.assertEqual(a.check_in(), Awareness((), ("storage", "media")))
        self.assertEqual(other.check_in(), Awareness((), None))
        self.assertEqual(b.check_in(), Awareness(("android",), None))
        self.assertEqual(a.check_in().recent_roles, ("founder",))
        now[0] = 30
        self.assertFalse(a.check_in().recent_roles)
        b.check_in()
        owner.revoke(b.device_id)
        self.assertFalse(a.check_in().recent_roles)
        self.assertRaises(Refused, b.check_in)
        self.assertNotIn("founder", repr(owner.receipts()))

    def test_check_in_response_bounds(self):
        from velvet_communications.sdk import Client, ProtocolError
        owner = self.start("home")
        app = self.endpoint().enroll(owner.invite())
        prefix = "aware-v1|" + owner.server_id() + "|"
        for raw in ["wrong|id|?|home", prefix+"backup,storage|-", prefix+"-|guest",
                    prefix+"-|home,android", prefix+"-|"+",".join(["home"]*16), prefix+"?|home|more"]:
            with patch.object(Client, "_request", return_value=raw):
                self.assertRaises(ProtocolError, app.check_in)

    def test_check_in_configuration(self):
        for entries in [["*:android"], ["a"*32+":unknown"], ["a"*32+":home"]*2,
                        [f"{n:032x}:module" for n in range(17)]]:
            self.assertRaises(ValueError, self.start, "home", surfaces=entries)
        self.assertRaises(ValueError, self.start, "founder", surfaces=["a"*32+":android"])

    def test_service_review_revocation_over_tls(self):
        from dataclasses import replace
        from velvet_communications.discovery import Registry
        owner = self.start("home")
        app = self.endpoint().enroll(owner.invite())
        owner.approve_status(app.device_id)
        owner = self.start("home", offers=["inference"], profile_readers=[app.device_id])
        app = replace(app, endpoint=self.endpoint())
        registry = Registry()
        registry.refresh(app, include_profile=True)
        plan = registry.plan("inference", local_available=False, candidates=[app])
        self.assertEqual(registry.review(plan, app).state, "review")
        self.assertFalse(registry.plan("jobs", local_available=False, candidates=[app]).candidates)
        owner.revoke(app.device_id)
        self.assertEqual(registry.review(plan, app).state, "unavailable")
        self.assertFalse(self.server.seen)

    def test_tracked_audit_loss_duplicate_and_restart(self):
        from dataclasses import replace
        from velvet_communications.sdk import Refused, ProtocolError
        owner = self.start("home", offers=["jobs"])
        app = self.endpoint().enroll(owner.invite())
        other = self.endpoint().enroll(owner.invite())
        for client in (app, other):
            owner.approve_status(client.device_id)
        self.assertRaises(Refused, app.latest_audit)
        grants = [client.device_id + ":audit" for client in (app, other)]
        owner = self.start("home", actions=grants)
        app, other = [replace(client, endpoint=self.endpoint()) for client in (app, other)]
        self.assertIsNone(app.submit_audit(lambda *_: False))
        self.assertIsNone(app.latest_audit())
        self.assertRaises(Refused, app.check_database, lambda _: True)
        reviewed = []
        def approve(server, job):
            self.assertEqual(server, owner.server_id())
            reviewed.append(job)
            return True
        from velvet_communications.sdk import Endpoint, LinkLost
        post = Endpoint._post
        def lose_response(endpoint, action, *args):
            result = post(endpoint, action, *args)
            if action == "run-audit":
                raise LinkLost("simulated lost acknowledgment")
            return result
        with patch.object(Endpoint, "_post", lose_response):
            self.assertRaises(LinkLost, app.submit_audit, approve)
        job = reviewed[0]
        self.assertEqual(app.latest_audit(job).state, "ok")
        self.assertIsNone(other.latest_audit())
        self.assertRaises(Refused, other._request, "run-audit", job)
        self.assertRaises(ProtocolError, app.latest_audit, "0"*32)
        self.assertEqual(app._request("run-audit", job), "audit|"+job+"|ok")
        owner = self.start("home", actions=grants)
        app = replace(app, endpoint=self.endpoint())
        self.assertEqual(app._request("run-audit", job), "audit|"+job+"|ok")
        self.assertEqual(sum(event == "action-audit-running" for _,event,_ in owner.receipts()), 1)
        self.assertNotIn(job, repr(owner.receipts()))
        owner.revoke(app.device_id)
        self.assertRaises(Refused, app.latest_audit)

    def test_audit_queue_interruption_and_revocation(self):
        from velvet_communications.server_actions import ServerActions
        owner = self.start("home")
        app = self.endpoint().enroll(owner.invite())
        owner.approve_status(app.device_id)
        raw = (app.device_id+"|"+app.token).encode()
        grants = [app.device_id+":audit"]
        actions = ServerActions("home", grants)
        def call(name, body=raw):
            return actions.handle(owner, self.server.relay, name+"-audit", body)
        def enqueue():
            ticket = call("review")[1].split(b"|")[1]
            body = raw+b"|"+ticket
            self.assertEqual(call("run", body), (200, b"audit|"+ticket+b"|queued"))
            self.assertEqual(call("run", body), call("latest"))
            self.assertEqual(call("review")[0], 409)
            return body
        body = enqueue()
        actions = ServerActions("home", grants)
        self.assertTrue(call("latest")[1].endswith(b"|interrupted"))
        self.assertEqual(call("run", body), call("latest"))
        self.assertFalse(actions.queue)
        enqueue()
        owner.revoke(app.device_id)
        actions.tick(owner)
        self.assertEqual(call("latest")[0], 403)
        self.assertNotIn("action-audit-running", repr(owner.receipts()))

    def test_audit_ticket_expiry(self):
        from velvet_communications.sdk import Refused, AuditResult, ProtocolError
        owner = self.start("home")
        app = self.endpoint().enroll(owner.invite())
        owner.approve_status(app.device_id)
        self.server.actions.grants.add((app.device_id, "audit"))
        self.server.actions.clock = lambda: 1
        ticket = app._request("review-audit").split("|")[1]
        self.server.actions.clock = lambda: 31
        self.assertRaises(Refused, app._request, "run-audit", ticket)
        for raw in ("audit|bad|ok", "audit|"+ticket+"|done", "audit|"+ticket+"|ok|extra"):
            self.assertRaises(ProtocolError, AuditResult.parse, raw)

    def test_audit_new_job_requires_new_confirmation(self):
        from velvet_communications.sdk import Refused, ProtocolError
        owner = self.start("home")
        app = self.endpoint().enroll(owner.invite())
        owner.approve_status(app.device_id)
        self.server.actions.grants.add((app.device_id, "audit"))
        first = app.submit_audit(lambda *_: True)
        self.assertEqual(first.state, "queued")
        self.assertEqual(app.latest_audit(first.job_id).state, "ok")
        second = app.submit_audit(lambda *_: True)
        self.assertNotEqual(first.job_id, second.job_id)
        self.assertRaises(ProtocolError, app.latest_audit, first.job_id)
        self.assertRaises(Refused, app._request, "run-audit", first.job_id)
        self.assertEqual(app.latest_audit(second.job_id).state, "ok")
        self.assertEqual(sum(event == "action-audit-running" for _,event,_ in owner.receipts()), 2)

    def inference_fixture(self, model, **options):
        from dataclasses import replace
        owner = self.start("home")
        a, b = [self.endpoint().enroll(owner.invite()) for _ in range(2)]
        for app in (a, b):
            owner.approve_status(app.device_id)
            owner.bind_identity(app.device_id, "a"*32)
        owner = self.start("home", offers=["inference"], inference_devices=[a.device_id],
                           model=model, **options)
        return owner, replace(a, endpoint=self.endpoint()), replace(b, endpoint=self.endpoint())

    def test_inference_https_loopback(self):
        import json
        from http.server import HTTPServer, BaseHTTPRequestHandler
        from velvet_communications.inference import loopback_model
        from velvet_communications.sdk import Refused
        captured = []
        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                captured.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                reply = json.dumps({"choices": [{"message": {"role": "assistant",
                                    "content": "Synthetic reply 🌙\nSecond line"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)
        http = HTTPServer(("127.0.0.1", 0), Model)
        worker = threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(http.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(http.shutdown)
        owner, app, other = self.inference_fixture(loopback_model("bench-model", http.server_port))
        question = "Synthetic question 🌙 | x"
        self.assertIsNone(app.ask_server(question, confirm=lambda *_: 1))
        self.assertFalse(self.server.inference.pending)
        self.assertRaises(Refused, other.ask_server, question, confirm=lambda *_: True)
        self.assertFalse(captured)
        answer = app.ask_server(question, confirm=lambda server, q: server == owner.server_id() and q == question)
        self.assertEqual(answer, "Synthetic reply 🌙\nSecond line")
        self.assertEqual(len(captured), 1)
        path, payload = captured[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(len(payload["messages"]), 2)
        self.assertEqual(payload["messages"][1], {"role": "user", "content": question})
        self.assertNotIn(app.token, repr(payload))
        self.assertNotIn(app.device_id, repr(payload))
        for value in (question, answer):
            self.assertNotIn(value.encode(), (self.folder/"home.sqlite3").read_bytes())

    def test_inference_expiry_and_replay(self):
        from velvet_communications.sdk import Refused
        from velvet_communications.inference import encode_text
        now, calls = [0], []
        owner, app, other = self.inference_fixture(lambda q: calls.append(q) or "answer", clock=lambda: now[0])
        def prepare():
            return app._request("prepare-inference").split("|")[2]+"|"+encode_text("Hello")
        body = prepare()
        now[0] = 30
        self.assertRaises(Refused, app._request, "infer", body)
        body = prepare()
        self.assertRaises(Refused, other._request, "infer", body)
        app._request("infer", body)
        self.assertRaises(Refused, app._request, "infer", body)
        self.assertEqual(calls, ["Hello"])
        owner.revoke(app.device_id)
        self.assertRaises(Refused, app._request, "prepare-inference")

    def test_inference_refuses_invalid_data_and_revocation(self):
        from velvet_communications.sdk import Refused
        owner, app, _ = self.inference_fixture(lambda _: "x"*4097)
        for q in ("", "a\nb", "x"*241, "🌙"*121, "<|system|>"):
            self.assertRaises(ValueError, app.ask_server, q, confirm=lambda *_: True)
        self.assertRaises(Refused, app.ask_server, "Test", confirm=lambda *_: True)
        def revoke(q):
            owner.revoke(app.device_id)
            return "Do not release"
        self.server.inference.model = revoke
        self.assertRaises(Refused, app.ask_server, "Test", confirm=lambda *_: True)

    def test_inference_requires_explicit_configuration(self):
        from velvet_communications.sdk import Refused
        for role, devices, offers in (("founder", ["a"*32], ["inference"]),
                                      ("home", ["*"], ["inference"]), ("home", ["a"*32], [])):
            self.assertRaises(ValueError, self.start, role, offers=offers, inference_devices=devices, model=str)
        owner = self.start("home", offers=["inference"])
        app = self.endpoint().enroll(owner.invite())
        owner.approve_status(app.device_id)
        self.assertRaises(Refused, app._request, "prepare-inference")
        self.server.inference.allowed = frozenset([app.device_id])
        self.assertRaises(Refused, app._request, "prepare-inference")

import json
import unittest
from dataclasses import replace
from pathlib import Path

from velvet_communications.mobile_demo import display, examples, query, reply


class MobileDemoTests(unittest.TestCase):
    def setUp(self):
        self.poll = query("demo-ios", "demo-home", 100)
        self.answer = reply(self.poll, 120)

    def test_vectors(self):
        path = Path(__file__).resolve().parents[1] / "examples/mobile-status-v1.json"
        rows = list(examples())
        self.assertEqual(rows, json.loads(path.read_text()))
        self.assertEqual(len({(r["client"], r["device"], r["display"]) for r in rows}), 12)

    def test_timeout_and_recovery(self):
        self.assertEqual(display(self.poll, None, 5099), "demo-waiting")
        self.assertEqual(display(self.poll, self.answer, 5100), "demo-offline")
        self.assertIsNone(reply(self.poll, 5100))
        fresh = query("demo-ios", "demo-home", 5200)
        self.assertEqual(display(fresh, reply(fresh, 5210), 5210), "demo-ready")

    def test_other_poll_or_device(self):
        for client, device, tick in [("demo-android", "demo-home", 100),
                                     ("demo-ios", "demo-founder", 100),
                                     ("demo-ios", "demo-home", 101)]:
            with self.assertRaises(ValueError):
                display(query(client, device, tick), self.answer, 130)

    def test_invalid_requests(self):
        for changes in [dict(payload=b'{"simulation":false}'), dict(ttl_ms=60000),
                        dict(destination_peer_id="live"), dict(payload_type="control")]:
            with self.assertRaises(ValueError):
                reply(replace(self.poll, **changes), 120)

    def test_invalid_replies(self):
        for changes in [dict(payload=b'{}'), dict(hop_limit=2), dict(created_at_ms=150)]:
            with self.assertRaises(ValueError):
                display(self.poll, replace(self.answer, **changes), 130)

    def test_restricted(self):
        self.assertEqual(display(self.poll, reply(self.poll, 110, "restricted"), 120),
                         "demo-restricted")

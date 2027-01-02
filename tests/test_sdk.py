import re
import unittest
from pathlib import Path
from unittest.mock import patch

from velvet_communications.sdk import Client, Endpoint, ProtocolError


class SDKChecks(unittest.TestCase):
    def setUp(self):
        self.endpoint = Endpoint("10.0.0.1", 8744, "a"*64, "server", "b"*32)
        self.client = Client(self.endpoint, "c"*32, "d"*64)

    def test_reject_invalid_routes_before_network(self):
        for address in ("10.0.0.1/other", "8.8.8.8", "example.org", "169.254.1.1", "::1"):
            self.assertRaises(ValueError, Endpoint, address, 8744, "a"*64, "home")
        self.assertRaises(ValueError, Endpoint, "10.0.0.1", 8744, "a"*64, "server", "../")
        self.assertRaises(ValueError, Endpoint, "10.0.0.1", 8744, "a"*64, "founder", "b"*32)
        self.assertRaises(ValueError, self.endpoint.enroll, "invalid")
        self.assertRaises(TypeError, self.client.retract_latest, True)

    def test_wrong_target_unknown_services_or_duplicate(self):
        for reply in ["server-v1|" + "c"*32 + "|media", "server-v1|" + "b"*32 + "|run",
                      "server-v1|" + "b"*32 + "|media,media"]:
            with patch.object(Endpoint, "_post", return_value=reply):
                self.assertRaises(ProtocolError, self.client.profile)

    def test_wrong_review_never_reaches_callback(self):
        with patch.object(Endpoint, "_post", return_value="check|" + "1"*32 + "|-") as request:
            self.assertRaises(ProtocolError, self.client.retract_latest, self.fail)
            self.assertEqual(request.call_count, 1)

    def test_no_retry_after_confirmation(self):
        with patch.object(Endpoint, "_post", side_effect=["check|" + "1"*32 + "|-",
                                                         ProtocolError("lost")]) as request:
            self.assertRaises(ProtocolError, self.client.check_database, lambda _: True)
            self.assertEqual(request.call_count, 2)

    def test_shared_mobile_vector(self):
        try:
            import cryptography
        except ImportError:
            self.skipTest("install handoff extra")
        from velvet_communications.sdk_handoff import take
        box = "AAECAwQFBgcICQoLwhnCvRJymDp02DLzWNcYbcdPecY+iJCZlFjR3YvIO7e0qj+pv0UmCxpez13jugk="
        endpoint = Endpoint("10.0.0.1", 8744, "a"*64, "server", "a"*32)
        client = Client(endpoint, "c"*32, "d"*64)
        with patch.object(Endpoint, "_post", return_value="b"*32 + "|" + box):
            item = take(client)
            result = item.preview("000102030405060708090a0b0c0d0e0f")
            self.assertEqual((result.question, result.answer), ("Question?", "Synthetic memory 🌙"))
            self.assertNotIn(box, repr(item))
            self.assertNotIn(result.answer, repr(result))

    def test_contract_paths_and_references(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("install dev extra")
        doc = yaml.safe_load((Path(__file__).resolve().parents[1] / "docs/velvet-v1.openapi.yaml").read_text())
        roles = {"founder": ["snapshot"], "home": [],
                 "server/{server_id}": ["profile", "send", "take", "review-check", "review-retract",
                                        "run-check", "run-retract"]}
        expected = {"/v1/pair/" + role + "/" + name for role, paths in roles.items()
                    for name in paths + ["status", "redeem"]}
        self.assertEqual(set(doc["paths"]), expected)
        ids = [node["post"]["operationId"] for node in doc["paths"].values()]
        self.assertEqual(len(set(ids)), len(ids))

        def visit(value):
            if isinstance(value, dict):
                if "$ref" in value:
                    target = doc
                    for part in value["$ref"].split("/")[1:]:
                        target = target[part]
                if "pattern" in value:
                    re.compile(value["pattern"])
                for item in value.values():
                    visit(item)
            elif isinstance(value, list):
                for item in value:
                    visit(item)
        visit(doc)

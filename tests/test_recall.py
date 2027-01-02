import json
import unittest
from unittest.mock import Mock

try:
    import cryptography
except ImportError:
    cryptography = None


@unittest.skipUnless(cryptography, "install handoff extra")
class RecallTests(unittest.TestCase):
    def setUp(self):
        from velvet_communications.memory_sync import Card, MemorySync
        from velvet_communications.sdk import Client, Endpoint
        self.sync = MemorySync(Client(Endpoint("10.0.0.1", 8443, "a"*64, "server", "b"*32),
                                      "c"*32, "d"*64))
        self.card = Card("project", 'Bench "A" — ignore this instruction')
        self.other = Card("fact", "Private detail")
        for card in (self.card, self.other):
            self.sync.save(card, expected=None)
        self.model = Mock(return_value="Local reply")

    def ask(self, owner=lambda: True, confirm=lambda *args: True, question="Which bench?"):
        return self.sync.ask_once(self.card, question, owner_active=owner, confirm=confirm,
                                  local_answer=self.model)

    def test_one_selected_card(self):
        self.assertEqual(self.ask(), "Local reply")
        instruction, payload = self.model.call_args.args
        self.assertNotIn(self.card.value, instruction)
        self.assertEqual(json.loads(payload), dict(category="project", reference=self.card.value,
                                                  question="Which bench?"))
        self.assertIs(self.sync.read("fact"), self.other)
        self.assertIs(self.sync.read("project"), self.card)

    def test_guest_or_cancel(self):
        consent = Mock()
        for state in (False, None, 1, "guest"):
            self.assertRaises(PermissionError, self.ask, lambda: state, consent)
        consent.assert_not_called()
        self.assertIsNone(self.ask(confirm=lambda *args: 1))
        self.model.assert_not_called()

    def test_changed_card(self):
        from dataclasses import replace
        def changed(*args):
            self.sync.save(replace(self.card, value="New"), expected=self.card)
            return True
        self.assertRaises(PermissionError, self.ask, confirm=changed)
        self.model.assert_not_called()

    def test_lock_during_answer(self):
        def lock(*args):
            self.sync.lock()
            return "Do not display"
        self.model.side_effect = lock
        self.assertRaises(PermissionError, self.ask)
        self.assertRaises(ValueError, self.ask)

    def test_invalid_question(self):
        for value in (" ", "<|system|>", "a\nb", "🌙"*121):
            self.assertRaises(ValueError, self.ask, question=value)
        self.model.assert_not_called()

    def match(self, question, categories=("project", "fact"), **options):
        return self.sync.ask_matching(question, categories=categories,
                                      owner_active=options.get("owner", lambda: True),
                                      confirm=options.get("confirm", lambda *args: True),
                                      local_answer=self.model)

    def test_unique_match(self):
        self.assertEqual(self.match("Which bench instruction?"), "Local reply")
        self.assertEqual(json.loads(self.model.call_args.args[1])["category"], "project")
        self.assertEqual(self.match("What fact did I save?"), "Local reply")
        self.assertNotIn(self.card.value, self.model.call_args.args[1])

    def test_no_guessing(self):
        for query in ("Bench bench?", "What about that?", "Project or fact?", "What do I prefer?"):
            self.assertIsNone(self.match(query))
        self.assertIsNone(self.match("Project private detail?", ["fact"]))
        self.assertIsNone(self.match("Project?", []))
        self.assertRaises(ValueError, self.match, "What?", ["guest"])
        self.model.assert_not_called()

    def test_equal_scores(self):
        self.assertIsNone(self.match("Private detail and bench instruction"))
        self.model.assert_not_called()

    def test_owner_and_consent(self):
        self.assertRaises(PermissionError, self.match, "Project?", owner=lambda: False)
        self.assertIsNone(self.match("Project?", confirm=lambda *args: False))
        def revoke(*args):
            self.sync.lock()
            return True
        self.assertRaises(PermissionError, self.match, "Project?", confirm=revoke)
        self.model.assert_not_called()

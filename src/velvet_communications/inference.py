"""C20 single-question, text-only adapter for an owner-managed loopback model."""
import base64
import http.client
import json
import re
import secrets

from .device_trust import Credential


def encode_text(value, answer=False):
    if type(value) is not str or not value.strip() or len(value.encode()) > (4096 if answer else 960):
        raise ValueError("Invalid text length")
    if not answer and ("<|" in value or "|>" in value or len(value.encode("utf-16-le")) > 480):
        raise ValueError("Invalid question")
    if any((ord(c) < 32 and not (answer and c == "\n")) or 127 <= ord(c) <= 159
           or 0x202a <= ord(c) <= 0x202e or 0x2066 <= ord(c) <= 0x2069 for c in value):
        raise ValueError("Invalid control character")
    return base64.b64encode(value.encode()).decode("ascii")


def decode_text(encoded, answer=False):
    value = base64.b64decode(encoded, validate=True).decode()
    if encode_text(value, answer) != encoded:
        raise ValueError("Invalid encoding")
    return value


def loopback_model(name, port):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", name) or not 1 <= port <= 65535:
        raise ValueError("Choose a local model ID and port")

    def generate(question):
        body = json.dumps({"model": name, "stream": False, "max_tokens": 192, "messages": [
            {"role": "system", "content": "You are Velvet. Answer briefly in plain text. You cannot take actions."},
            {"role": "user", "content": question}]})
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("Model unavailable")
            raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError("Oversized model response")
            message = json.loads(raw)["choices"][0]["message"]
            if message["role"] != "assistant" or message.get("tool_calls") or message.get("function_call"):
                raise ValueError("Expected plain assistant text")
            return message["content"].replace("\r\n", "\n")
        finally:
            conn.close()
    return generate


class Inference:
    def __init__(self, role, offers, readers, model, clock):
        self.allowed = frozenset(readers)
        if (bool(self.allowed) != (model is not None) or
                (self.allowed and (role != "home" or "inference" not in offers or not callable(model))) or
                any(not re.fullmatch("[0-9a-f]{32}", device) for device in self.allowed)):
            raise ValueError("Require server inference offer, explicit device grants and a local model")
        self.model = model
        self.clock = clock
        self.pending = {}

    def expire(self):
        now = self.clock()
        for device, (_, issued) in list(self.pending.items()):
            if not 0 <= now - issued < 30:
                del self.pending[device]

    def handle(self, server, action, raw):
        if not re.fullmatch(rb"[0-9a-f]{32}[|][0-9a-f]{64}", raw[:97]):
            return 400, b""
        key = Credential(*raw[:97].decode("ascii").split("|"))
        if key.device_id not in self.allowed:
            return 403, b""
        self.expire()
        try:
            server.registry.identity_for(key)
            if action == "prepare-inference":
                ticket = secrets.token_hex(16)
                self.pending[key.device_id] = (ticket, self.clock())
                return 200, f"infer-v1|{server.server_id}|{ticket}".encode("ascii")
            if action != "infer" or not re.fullmatch(rb"[|][0-9a-f]{32}[|][A-Za-z0-9+/=]+", raw[97:]):
                return 400, b""
            current = self.pending.get(key.device_id)
            if not current or not secrets.compare_digest(current[0], raw[98:130].decode("ascii")):
                return 409, b""
            del self.pending[key.device_id]
            try:
                question = decode_text(raw[131:].decode("ascii"))
            except ValueError:
                return 400, b""
            try:
                answer = encode_text(self.model(question), answer=True)
            except Exception:
                return 503, b""
            server.registry.identity_for(key)
            return 200, f"answer-v1|{current[0]}|{answer}".encode("ascii")
        except PermissionError:
            return 403, b""

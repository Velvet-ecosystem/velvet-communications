"""Optional C7 interoperability for SDK clients. Install the handoff extra."""
import base64
import secrets
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .sdk import Client, ProtocolError, _hex


@dataclass(frozen=True, repr=False)
class Exchange:
    question: str
    answer: str

    def __post_init__(self):
        for text, maximum in ((self.question, 280), (self.answer, 400)):
            if (type(text) is not str or not text.strip() or len(text.encode("utf-16-le")) > maximum * 2
                    or "<|" in text or "|>" in text or any(
                        ord(c) < 32 or 127 <= ord(c) <= 159 or
                        0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069 for c in text)):
                raise ValueError("Invalid exchange")


def _context(server, sender, recipient):
    if not all(_hex(item) for item in (server, sender, recipient)) or sender == recipient:
        raise ValueError("Invalid handoff route")
    return ("velvet-c7:" + ":".join((server, sender, recipient))).encode("ascii")


def send(client: Client, recipient: str, exchange: Exchange) -> str:
    """After owner review, send one exchange and return the private display code."""
    context = _context(client._server(), client.device_id, recipient)
    key = AESGCM.generate_key(bit_length=128)
    nonce = secrets.token_bytes(12)
    plain = (exchange.question + "\n" + exchange.answer).encode("utf-8")
    box = nonce + AESGCM(key).encrypt(nonce, plain, context)
    if client._request("send", recipient + "|" + base64.b64encode(box).decode("ascii")) != "queued":
        raise ProtocolError("Unconfirmed handoff")
    return key.hex()


@dataclass(frozen=True)
class Pickup:
    sender: str
    _context: bytes = field(repr=False)
    _box: bytes = field(repr=False)

    def preview(self, code: str) -> Exchange:
        if not _hex(code):
            raise ValueError("Invalid handoff code")
        try:
            clear = AESGCM(bytes.fromhex(code)).decrypt(self._box[:12], self._box[12:], self._context)
            question, answer = clear.decode("utf-8").split("\n")
            return Exchange(question, answer)
        except (ValueError, InvalidTag):
            raise ProtocolError("Wrong code or invalid exchange") from None


def take(client: Client) -> Pickup:
    """Consume once. Verify the sender before previewing locally."""
    server = client._server()
    reply = client._request("take", limit=2793)
    try:
        sender, encoded = reply.split("|")
        context = _context(server, sender, client.device_id)
        box = base64.b64decode(encoded, validate=True)
        if not 31 <= len(box) <= 2069:
            raise ValueError()
    except ValueError:
        raise ProtocolError("Invalid handoff response") from None
    return Pickup(sender, context, box)

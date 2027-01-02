"""Interactive private bench. Run only on a trusted, non-recorded local terminal."""
import getpass
import sys
import warnings

from velvet_communications.continuity import ConversationSession, Exchange
from velvet_communications.sdk import Client, Endpoint, ProtocolError


def private(prompt):
    return getpass.getpass(prompt)


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError()
    warnings.simplefilter("error", getpass.GetPassWarning)
    endpoint = Endpoint(input("Server IPv4 > "), int(input("Port > ")),
                        input("Verified certificate fingerprint > "), "server",
                        input("Verified server ID > "), input("Local CA file (optional) > ") or None)
    client = Client(endpoint, input("This app's enrolled device ID > "), private("App token > "))
    if not client.approved():
        raise ProtocolError("Unapproved")
    session = ConversationSession(client)

    def review(server, recipient, turn):
        print("Server", server, "Recipient", recipient)
        print(turn.question, turn.answer, sep="\n")
        return input("Type SEND to share this pair > ") == "SEND"

    try:
        while True:
            action = input("receive / send / quit > ")
            if action == "receive":
                sender = input("Verified sender ID (pickup consumes the next item) > ")
                session.receive(sender)
                for _ in range(3):
                    try:
                        preview = session.preview(private("Private code > ").replace(" ", ""))
                        break
                    except (ProtocolError, ValueError):
                        print("Check the code and expiry.")
                else:
                    session.discard()
                    continue
                print(preview.question, preview.answer, sep="\n")
                if session.resume(preview, confirmed=input("Type RESUME to replace context > ") == "RESUME"):
                    print("One exchange active in this session.")
            elif action == "send":
                peer = input("Verified recipient ID > ")
                turn = session.current
                if turn is None or input("Type CURRENT to select the active pair, otherwise enter a new pair > ") != "CURRENT":
                    turn = Exchange(private("Question > "), private("Answer > "))
                code = session.share(peer, turn, confirm=review)
                if code:
                    print("Private pickup code", code)
            elif action == "quit":
                break
    finally:
        session.lock()


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, ValueError, OSError, ProtocolError, getpass.GetPassWarning):
        sys.exit("Stopped. Check both devices before retrying. Clear terminal scrollback.")

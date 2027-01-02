"""List unverified Velvet announcements on one user-selected LAN."""
import argparse

from velvet_communications.discovery import browse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("interface", help="This computer's private LAN IPv4 address")
    args = parser.parse_args()
    hints = browse(args.interface)
    print("Unverified announcements seen during the last six seconds:", len(hints))
    for hint in hints:
        print(hint.role, hint.code)
    print("Compare with the owner console. Verify the address, certificate and ID separately.")


if __name__ == "__main__":
    main()

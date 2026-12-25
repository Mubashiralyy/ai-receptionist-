"""Save a Deepgram key without echoing it, putting it in history or calling a provider."""

import getpass
import os
import re
import sys
from pathlib import Path

from dotenv import set_key

CONFIG = Path(__file__).with_name(".env")


def main():
    if not sys.stdin.isatty():
        raise SystemExit("Use the local setup window to enter a private key.")
    key = getpass.getpass(
        "Deepgram API key (hidden, not saved in command history): "
    ).strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{20,256}", key):
        raise SystemExit("Invalid key format. No change made.")
    if not CONFIG.exists():
        CONFIG.touch(mode=0o600)
    set_key(os.fspath(CONFIG), "DEEPGRAM_API_KEY", key, quote_mode="never")
    set_key(os.fspath(CONFIG), "PHONE_PROVIDER", "deepgram", quote_mode="never")
    print(
        "Saved locally. The next incoming call on the updated worker will use Deepgram."
    )


if __name__ == "__main__":
    main()

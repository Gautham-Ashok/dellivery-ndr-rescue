"""Explicit, local setup. Never print the key or replace existing settings."""

import os
import re
import secrets
import subprocess
import sys

from cryptography.fernet import Fernet
from dotenv.parser import parse_stream

from backend.app.core.config import ROOT


def setup(name="PAYLOAD_ENCRYPTION_KEY"):
    if name not in ("PAYLOAD_ENCRYPTION_KEY", "IDENTITY_HMAC_KEY"):
        return False
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True).returncode

    if git("check-ignore", "-q", ".env") != 0 or git("ls-files", "--error-unmatch", ".env") != 1:
        return False
    path = ROOT / ".env"
    if path.is_symlink() or os.getenv(name):
        return False
    with path.open(encoding="utf-8-sig") as source:
        entries = list(parse_stream(source))
    keys = [e for e in entries if (e.key or "").upper() == name]
    if any(e.error for e in entries) or len(keys) > 1 or (keys and keys[0].value):
        return False

    # Only accept a simple empty placeholder or append a new entry.
    value = secrets.token_urlsafe(32).encode() if name == "IDENTITY_HMAC_KEY" else Fernet.generate_key()
    with path.open("r+b") as file:
        original = file.read()
        if keys:
            match = re.search(rb"(?im)^" + name.encode() + rb"=(?=\r?$)", original)
            if not match:
                return False
            file.seek(match.end())
            file.write(value + original[match.end():])
        else:
            file.seek(0, 2)
            file.write(b"\n" + name.encode() + b"=" + value + b"\n")
    return True


if __name__ == "__main__":
    try:
        done = ((sys.argv[1:] == ["--generate"] and setup())
                or (sys.argv[1:] == ["--generate-identity"] and setup("IDENTITY_HMAC_KEY")))
    except Exception:
        done = False
    print("Key added." if done else "Setup declined or unavailable. Check local configuration.")
    sys.exit(0 if done else 1)

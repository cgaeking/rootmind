"""Encryption of the e-mail passwords in ``config.yaml``.

The key is random, in its own owner-only file ``data/mail_key.txt``, and works
the same on every system. ``config.yaml`` alone (a backup, a file sent along
with a bug report) therefore does not reveal a password. It does not protect
against someone who can read both files.
"""

from __future__ import annotations

import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

KEY_FILE_NAME = "mail_key.txt"

_lock = threading.Lock()


class PasswordUnreadableError(Exception):
    """The stored password does not belong to the key file (or the file is gone)."""

    def __init__(self) -> None:
        super().__init__("The saved password cannot be read. Enter it again.")


def key_path(home: Path) -> Path:
    return home / "data" / KEY_FILE_NAME


def encrypt(home: Path, password: str) -> str:
    """The form of ``password`` that is stored; creates the key file when it is missing."""
    from ..config import _write_private_atomic

    path = key_path(home)
    with _lock:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_private_atomic(path, Fernet.generate_key().decode("ascii"))
        key = path.read_text(encoding="ascii").strip()
    return Fernet(key).encrypt(password.encode("utf-8")).decode("ascii")


def decrypt(home: Path, stored: str) -> str:
    """The password for a value of :func:`encrypt`.

    Raises:
        PasswordUnreadableError: another key was used, or the key file is missing.
    """
    try:
        key = key_path(home).read_text(encoding="ascii").strip()
        return Fernet(key).decrypt(stored.encode("ascii")).decode("utf-8")
    except (OSError, ValueError, InvalidToken):
        raise PasswordUnreadableError from None

"""E-mail accounts (IMAP, read-only) as a document source.

- :mod:`.secret`: the stored form of an account's password.
- :mod:`.client`: the IMAP connection; it never changes the mailbox.
- :mod:`.message`: text and attachments of a raw e-mail.
- :mod:`.connector`: a configured account.
- :mod:`.sync`: brings the index up to date with the mailbox.
"""

from .client import Mailbox, MailError, MailLoginError
from .connector import MailConnector

__all__ = ["MailConnector", "MailError", "MailLoginError", "Mailbox"]

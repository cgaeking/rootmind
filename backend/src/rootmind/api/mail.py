"""REST routes for e-mail accounts, and for opening an e-mail hit.

An account's password goes in only: no route returns it, in any form.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..config import (
    MAIL_TYPE,
    ConnectorConfig,
    MailAccountConfig,
    active_config_path,
    app_home,
    load_config,
    save_mail_accounts,
)
from ..mail import Mailbox, MailError, MailLoginError, message
from ..mail.client import IMAPS_PORT, folder_label
from ..mail.secret import PasswordUnreadableError, encrypt

logger = logging.getLogger(__name__)

_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?|[0-9A-Fa-f:]{2,45}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class MailAccountBody(BaseModel):
    """A new account, or a new password for an existing one (same user name and server).

    Missing values are reported by the route: a validation error would repeat
    the whole body with the password.
    """

    host: str = ""
    port: int = IMAPS_PORT
    username: str = Field("", description="Usually the e-mail address")
    password: str = ""
    ocr: bool | None = Field(
        None, description="Read scanned attachments; keeps its value if left out"
    )
    ignore_spam_trash: bool | None = Field(
        None,
        description="Leave spam and trash out of the index; if left out, on for a new account "
        "and unchanged for an existing one",
    )


class MailAccountUpdate(BaseModel):
    """What is left out keeps its value."""

    ocr: bool | None = Field(None, description="Read scanned attachments")
    ignore_spam_trash: bool | None = Field(
        None, description="Leave spam and trash out of the index, from the next sync on"
    )


def _account(connector: ConnectorConfig) -> dict[str, Any]:
    assert connector.mail is not None  # noqa: S101 (for the type checker)
    return {
        "name": connector.name,
        "username": connector.mail.username,
        "host": connector.mail.host,
        "port": connector.mail.port,
        "ocr": connector.ocr,
        "ignore_spam_trash": connector.mail.ignore_spam_trash,
    }


def _mail_accounts(connectors: list[ConnectorConfig]) -> list[ConnectorConfig]:
    return [c for c in connectors if c.type == MAIL_TYPE and c.mail is not None]


def _new_name(username: str, taken: set[str]) -> str:
    base = "mail-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", username).strip("-.") or "account")
    name, n = base, 2
    while name.lower() in taken:
        name, n = f"{base}-{n}", n + 1
    return name


def add_mail_routes(router: APIRouter, app_state: Any, configured_meta: Any) -> None:
    """Add the routes to the API's router (``configured_meta``: see ``create_router``)."""

    def save(accounts: list[ConnectorConfig]) -> None:
        from .app import reload_app_state

        save_mail_accounts(accounts, active_config_path())
        reload_app_state()

    @router.get("/mail/accounts", tags=["Mail"])
    def list_mail_accounts():
        """The e-mail accounts, without their passwords."""
        return {"accounts": [_account(c) for c in _mail_accounts(app_state.config.connectors)]}

    @router.post("/mail/accounts", tags=["Mail"])
    def save_mail_account(body: MailAccountBody):
        """Add an account and start indexing it, or change the password of an existing one.

        The login is tried first; nothing is saved when it fails: 400 when the
        server refuses the user name or password, 502 when it cannot be reached.
        """
        from .app import config_update_lock, scheduler_disabled

        host, username = body.host.strip(), body.username.strip()
        if not _HOST.fullmatch(host):
            raise HTTPException(status_code=400, detail="Not the name of a mail server.")
        if not 1 <= body.port <= 65535:
            raise HTTPException(status_code=400, detail="Not a valid port.")
        if not username or not body.password:
            raise HTTPException(status_code=400, detail="Enter the user name and password.")
        if _CONTROL.search(username) or _CONTROL.search(body.password):
            raise HTTPException(
                status_code=400, detail="The user name or password has a line break in it."
            )
        try:
            with Mailbox(host, body.port, username, body.password) as box:
                box.folders()
        except MailLoginError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        except MailError as e:
            raise HTTPException(status_code=502, detail=str(e)) from None

        with config_update_lock:
            connectors = load_config(active_config_path()).connectors
            accounts = _mail_accounts(connectors)
            entry = next(
                (
                    a
                    for a in accounts
                    if a.mail
                    and (a.mail.username.lower(), a.mail.host.lower())
                    == (username.lower(), host.lower())
                ),
                None,
            )
            if entry is None:
                taken = {c.name.lower() for c in connectors}
                entry = ConnectorConfig(name=_new_name(username, taken), type=MAIL_TYPE)
                accounts.append(entry)
            ignore = body.ignore_spam_trash
            if ignore is None:
                ignore = entry.mail.ignore_spam_trash if entry.mail else True
            entry.mail = MailAccountConfig(
                host=host,
                port=body.port,
                username=username,
                password=encrypt(app_home(), body.password),
                ignore_spam_trash=ignore,
            )
            if body.ocr is not None:
                entry.ocr = body.ocr
            save(accounts)
        logger.info("E-mail account %s saved", entry.name)
        if not scheduler_disabled():
            # Refused while another sync runs; the schedule then picks it up.
            app_state.sync_manager.start_background(connector_name=entry.name)
        return _account(entry)

    def change(name: str) -> tuple[list[ConnectorConfig], ConnectorConfig]:
        accounts = _mail_accounts(load_config(active_config_path()).connectors)
        for account in accounts:
            if account.name == name:
                return accounts, account
        raise HTTPException(status_code=404, detail="No such e-mail account")

    @router.patch("/mail/accounts/{name}", tags=["Mail"])
    def update_mail_account(name: str, body: MailAccountUpdate):
        """Change text recognition (OCR) or whether spam and trash are ignored."""
        from .app import config_update_lock

        with config_update_lock:
            accounts, account = change(name)
            if body.ocr is not None:
                account.ocr = body.ocr
            if account.mail is not None and body.ignore_spam_trash is not None:
                account.mail.ignore_spam_trash = body.ignore_spam_trash
            save(accounts)
        return _account(account)

    @router.delete("/mail/accounts/{name}", tags=["Mail"])
    def remove_mail_account(name: str):
        """Remove an account with its password and its part of the index; the mailbox stays."""
        from .app import config_update_lock

        with config_update_lock:
            accounts, account = change(name)
            save([a for a in accounts if a is not account])
        return {"removed": name}

    # --- from a hit to the e-mail ---------------------------------------------------------

    def fetch_raw(doc_id: str) -> tuple[Any, str, bytes]:
        """The document's row, the folder and the raw message, live from the server."""
        meta = configured_meta(doc_id)
        row = app_state.db.mail_document(doc_id)
        connector = app_state.connectors.get(meta["connector_name"])
        if row is None or connector is None:
            raise HTTPException(status_code=404, detail="This document is not an e-mail")
        try:
            folder, raw = connector.fetch(row.message_key)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from None
        except (MailError, PasswordUnreadableError) as e:
            raise HTTPException(status_code=502, detail=str(e)) from None
        return row, folder, raw

    def fetch(doc_id: str) -> tuple[Any, str, message.Mail]:
        row, folder, raw = fetch_raw(doc_id)
        return row, folder, message.parse(raw)

    @router.get("/documents/{doc_id}/mail", tags=["Mail"])
    def read_mail(doc_id: str):
        """The e-mail of a hit, read live from the mail server (plain text only).

        ``attachment`` is the position of the hit itself when it is an attachment.
        """
        row, folder, mail = fetch(doc_id)
        return {
            "doc_id": doc_id,
            "folder": folder_label(folder),
            "subject": mail.subject,
            "from": mail.sender,
            "to": mail.to,
            "cc": mail.cc,
            "date": mail.date.isoformat() if mail.date else None,
            "text": mail.text,
            "attachment": row.attachment,
            "attachments": [
                {"index": a.index, "name": a.name, "size_bytes": len(a.data)}
                for a in mail.attachments
            ],
        }

    @router.get("/documents/{doc_id}/mail/message", tags=["Mail"])
    def read_raw_mail(doc_id: str):
        """The whole e-mail of a hit as an .eml file, read live from the mail server."""
        return download(message.as_received(fetch_raw(doc_id)[2]), "message.eml")

    @router.get("/documents/{doc_id}/mail/attachments/{index}", tags=["Mail"])
    def read_mail_attachment(doc_id: str, index: int):
        """One attachment of a hit's e-mail, read live from the mail server."""
        return attachment_response(fetch(doc_id)[2], index)

    @router.get("/documents/{doc_id}/mail/attachment", tags=["Mail"])
    def read_own_attachment(doc_id: str):
        """The attachment that the hit itself is, read live from the mail server."""
        row, _folder, mail = fetch(doc_id)
        return attachment_response(mail, -1 if row.attachment is None else row.attachment)

    def attachment_response(mail: message.Mail, index: int) -> Response:
        if not 0 <= index < len(mail.attachments):
            raise HTTPException(status_code=404, detail="No such attachment")
        attachment = mail.attachments[index]
        return download(attachment.data, attachment.name)

    def download(data: bytes, name: str) -> Response:
        return Response(
            data,
            # Never the type the e-mail claims: a browser must not run it.
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

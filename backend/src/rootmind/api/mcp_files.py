"""REST routes for opening documents in MCP clients (see :mod:`rootmind.document_files`)."""

from __future__ import annotations

import logging
import os
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..config import active_config_path, app_home, get_config, load_config, save_mcp_http
from ..document_files import (
    FILES_PATH,
    MAX_FILE_BYTES,
    SIGNATURE_HEADER,
    TIME_HEADER,
    signature_valid,
)
from ..mail import MailError, message
from ..mail.secret import PasswordUnreadableError

logger = logging.getLogger(__name__)


class OpenDocumentsBody(BaseModel):
    enabled: bool


def _mcp_token() -> str:
    from ..mcp_http import TOKEN_FILE_NAME

    try:
        return (app_home() / "data" / TOKEN_FILE_NAME).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def add_mcp_file_routes(router: APIRouter, app_state: Any, configured_meta: Any) -> None:
    """Add the routes to the API's router (``configured_meta``: see ``create_router``)."""

    @router.get("/mcp/documents", tags=["MCP"])
    def get_open_documents():
        """Whether MCP clients may show and save original files."""
        return {"enabled": load_config(active_config_path()).mcp_http.open_documents}

    @router.post("/mcp/documents", tags=["MCP"])
    def set_open_documents(body: OpenDocumentsBody, request: Request):
        """Allow or stop it; the MCP server follows with its next request."""
        from .app import config_update_lock

        server = request.scope.get("server")
        with config_update_lock:
            saved = save_mcp_http(
                {
                    "open_documents": body.enabled,
                    "backend_port": server[1] if body.enabled and server else None,
                },
                active_config_path(),
            )
            get_config().mcp_http = saved.mcp_http
        logger.info("Opening documents over MCP: %s", "on" if body.enabled else "off")
        return {"enabled": body.enabled}

    @router.get(FILES_PATH + "{doc_id}", include_in_schema=False)
    def read_original(doc_id: str, request: Request):
        """The original file of a document, for the MCP server only (signed request)."""
        if not signature_valid(
            _mcp_token(),
            doc_id,
            request.headers.get(TIME_HEADER),
            request.headers.get(SIGNATURE_HEADER),
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid signature",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not get_config().mcp_http.open_documents:
            raise HTTPException(status_code=403, detail="Opening documents is off")
        meta = configured_meta(doc_id)
        connector = app_state.connectors.get(meta["connector_name"])
        if connector is None:
            raise HTTPException(status_code=404, detail="The folder is not available")
        mail = app_state.db.mail_document(doc_id)
        try:
            if mail is not None:
                data = _from_mail(connector, mail)
            else:
                path = connector.resolve_path(meta["file_path"])
                if os.lstat(path).st_size > MAX_FILE_BYTES:
                    raise HTTPException(status_code=413, detail="The file is too large")
                data = connector.read_file(meta["file_path"])
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="The file no longer exists") from None
        except (MailError, PasswordUnreadableError) as e:
            raise HTTPException(status_code=502, detail=str(e)) from None
        except (OSError, ValueError) as e:
            logger.warning("Cannot read document %s for MCP: %s", doc_id, e)
            raise HTTPException(status_code=403, detail="The file cannot be read") from None
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="The file is too large")
        return Response(
            data,
            media_type="application/octet-stream",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


def _from_mail(connector: Any, row: Any) -> bytes:
    """The e-mail or the attachment that ``row`` is, live from the mail server."""
    _folder, raw = connector.fetch(row.message_key)
    if row.attachment is None:
        return message.as_received(raw)
    attachments = message.parse(raw).attachments
    if row.attachment >= len(attachments):
        raise FileNotFoundError(row.attachment)
    return attachments[row.attachment].data

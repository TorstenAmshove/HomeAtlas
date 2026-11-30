"""FastAPI application: auth, inventory, accounts, documentation, scans, and the assistant.

Two cross-cutting rules the routes below implement consistently:

* **Secrets leave the server only on explicit, per-item request.** API keys come back from
  `GET /api/settings` masked, and a stored password is returned only by
  `GET /api/accounts/{id}/secret` -- an admin-only route that fetches exactly one secret. Nothing
  bulk-returns plaintext, so an over-broad frontend fetch can't leak the credential store.
* **MEMBER is a real read-only role.** It exists so the household can look things up and use the
  troubleshooting chat without also getting the router password; `require_admin` guards every
  mutating and every secret-revealing route -- with one deliberate exception: the chat assistant's
  `set_switch` tool (see `tools.py`) lets any authenticated role, and any external MCP client, turn
  a known switch/light on or off or move a shutter (never a garage door/gate, ADR-0013). That's a scoped, explicit product decision (see `switch_admin.py`
  and `tools.py`'s module docstrings), not an oversight. There are no direct REST switching routes
  (ADR-0023): switching happens only through that tool.
"""
from __future__ import annotations

import json
import logging
import math
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from . import (auth, crypto, db, mcp_server, monitor as monitor_module, pipeline)
from . import routes
from .deps import logger, reject_invalid_unicode
from .version import app_version
from .routes.settings import _migrate_plaintext_secrets

# Re-exported for tests and anything that used to import them from here: these are the very
# objects the routes depend on, so `app.dependency_overrides[main.current_user]` keeps working.
from .deps import current_user, require_admin  # noqa: E402,F401

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    _migrate_plaintext_secrets()
    db.abandon_stale_scans()
    bootstrap = auth.ensure_admin_bootstrapped()
    generated = bootstrap.password
    if bootstrap.reason:
        logger.warning(
            "ADMIN_PASSWORD erfuellt die Passwortrichtlinie nicht (%s) -- es wurde ein Passwort generiert.",
            bootstrap.reason,
        )
    if generated:
        logger.warning(
            "=" * 72 + "\nHomeAtlas: Erster Start. Anmeldedaten:\n"
            "  Benutzer:  %s\n  Passwort:  %s\n"
            "Dieses Passwort wird nur EINMAL angezeigt. Bitte notieren und nach dem Login\n"
            "unter Einstellungen -> Konto aendern.\n" + "=" * 72,
            os.environ.get("ADMIN_USERNAME", "admin"), generated,
        )
    monitor_module.monitor.start()
    pipeline.scheduler.start()
    # The MCP session manager needs its task group alive for the app's whole lifetime, same as
    # the monitor above -- see mcp_server.py.
    async with mcp_server.session_manager.run():
        try:
            yield
        finally:
            await monitor_module.monitor.stop()
            await pipeline.scheduler.stop()


app = FastAPI(title="HomeAtlas", version=app_version(), lifespan=lifespan)
app.mount("/api/mcp", mcp_server.asgi_app)


@app.exception_handler(crypto.SecretUnreadable)
async def _secret_unreadable_handler(_request, exc: crypto.SecretUnreadable):
    """Any route that uses a stored secret and can't decrypt it answers 409 -- never proceeds with
    an empty password (#118). The message carries no token or plaintext."""
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def _validation_error_handler(_request, exc: RequestValidationError):
    """FastAPI's own 422 body, but as ASCII JSON: it echoes the rejected input, and a lone surrogate
    in there cannot be encoded as UTF-8, which turned the 422 into a 500. A body that isn't declared
    as JSON is echoed as raw bytes; whatever is not UTF-8 in there becomes U+FFFD, for the same reason.
    Python also parses `NaN`, `Infinity` and `1e999`, which JSON cannot express: echoed as strings."""
    detail = jsonable_encoder(exc.errors(), custom_encoder={
        bytes: lambda raw: raw.decode(errors="replace"),
        float: lambda number: number if math.isfinite(number) else str(number),
    })
    body = json.dumps({"detail": detail}, allow_nan=False)
    return Response(body, status_code=422, media_type="application/json")


# One router per capability group (see docs/specs/README.md). Order matters only where two
# routes could match the same path; it is the order the routes had in this file before the split.
app.include_router(routes.auth.router)  # checks its own fields for invalid Unicode
for _routes in (routes.settings, routes.systems, routes.accounts, routes.docs,
                routes.scans, routes.diagnostics, routes.chat, routes.overview, routes.knx):
    app.include_router(_routes.router, dependencies=[Depends(reject_invalid_unicode)])

"""The dashboard's FastAPI backend: a JSON API under /api, plus the built React page.

It only answers requests addressed to 127.0.0.1 or localhost (so another website cannot reach it through
DNS tricks), and changes settings only for requests carrying the X-Dashboard header, which other
websites' scripts cannot send without permission.
"""
import logging
import math
import os
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from halving.dashboard import views
from halving.data import load_config, price_files, require_files
from halving.paper.alpaca import PAPER_URL, Alpaca
from halving.settings import current, effective, save_overrides

log = logging.getLogger("halving.dashboard")
STATIC = Path(__file__).with_name("static")           # the built React app (npm run build in frontend/)
Settings = dict[str, bool | int | float | str]


def clean(value):
    """Make `value` JSON-safe: NaN becomes null, numpy numbers become plain numbers."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer, int)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if math.isnan(value) or math.isinf(value) else float(value)
    if isinstance(value, pd.Timestamp):
        return views.day(value)
    return value


def from_dashboard(x_dashboard: str | None = Header(default=None)):
    if x_dashboard != "1":
        raise HTTPException(403, "changes are only accepted from the dashboard page")


def create_app(config_path="config.yaml", client_factory=None):
    config_path = Path(config_path).resolve()
    root = config_path.parent

    def base():
        return load_config(config_path)

    def config():
        return effective(base(), root)

    def files(cfg):
        found = price_files(cfg, root)
        require_files(found)
        return found

    def alpaca():
        load_dotenv(root / ".env")
        return Alpaca(os.environ.get("ALPACA_BASE_URL") or PAPER_URL, os.environ.get("ALPACA_API_KEY_ID", ""),
                      os.environ.get("ALPACA_API_SECRET_KEY", ""), retry=base()["paper"]["retry"])

    make_client = client_factory or alpaca
    app = FastAPI(title="Halving strategy dashboard", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(ValueError)
    async def bad_value(request, error):
        return JSONResponse({"detail": str(error)}, status_code=400)

    @app.exception_handler(Exception)
    async def failed(request, error):
        log.exception("%s %s failed", request.method, request.url.path)
        return JSONResponse({"detail": f"{type(error).__name__}: {error}"}, status_code=500)

    @app.get("/api/account")
    def account():
        cfg = base()
        client, error = None, None
        try:
            client = make_client()
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
        db = root / cfg["data"]["dir"] / cfg["paper"]["db"]
        return JSONResponse(clean(views.account_page(db, client, cfg["paper"]["symbols"], error)))

    @app.get("/api/signals")
    def signals():
        cfg = config()
        return JSONResponse(clean(views.signals_page(cfg, files(cfg))))

    @app.get("/api/settings")
    def settings():
        return JSONResponse(clean(views.settings_page(base(), config())))

    @app.post("/api/settings/test", dependencies=[Depends(from_dashboard)])
    def test_settings(values: Settings = Body(default_factory=dict)):
        cfg = config()
        return JSONResponse(clean(views.test_settings(cfg, files(cfg), values)))

    @app.post("/api/settings", dependencies=[Depends(from_dashboard)])
    def save_settings(values: Settings = Body(default_factory=dict)):
        changed = save_overrides(base(), root, {**current(config()), **values})
        log.info("settings saved: %s", changed or "back to config.yaml")
        return JSONResponse(clean(views.settings_page(base(), config())))

    if (STATIC / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def page():
            return FileResponse(STATIC / "index.html")

    return app

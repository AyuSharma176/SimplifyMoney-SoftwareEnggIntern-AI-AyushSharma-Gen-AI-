"""Local HTTP demo. One opaque bearer token per simulated customer."""
import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .ai.status import load_env
from .service import command, health_status
from .store import digest, history, initialize, register, snapshot, tick, trace, transaction

WEB = Path(__file__).resolve().parents[1] / "web"
Key = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9._:-]{1,100}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Message(Input):
    message: str = Field(min_length=1, max_length=500)


class Clock(Input):
    days: int = Field(ge=0, le=366)


class Feed(Input):
    available: bool


async def worker(path):
    while True:
        try:
            await asyncio.to_thread(tick, path)
        except Exception:
            logging.exception("Scheduler tick failed. Retrying in 15 seconds.")
        await asyncio.sleep(15)


def create_app(path=None):
    load_env()
    path = path or os.getenv("GOLD_DB", "data/gold.sqlite")

    @asynccontextmanager
    async def lifespan(app):
        initialize(path)
        runner = asyncio.create_task(worker(path))
        try:
            yield
        finally:
            runner.cancel()
            with suppress(asyncio.CancelledError):
                await runner

    app = FastAPI(title="Aurum · digital gold simulator", version="1.0", lifespan=lifespan)

    def identify(creds: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
        with transaction(path, False) as db:
            r = db.execute("SELECT id FROM users WHERE token_digest=?", (digest(creds.credentials),)).fetchone()
        if r is None:
            raise HTTPException(401, "Unknown session")
        return r["id"]

    def send(user, key, op, **args):
        status, body = command(path, user, key, op, **args)
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/health")
    def health():
        with transaction(path, False) as db:
            db.execute("SELECT id FROM users LIMIT 1")
        return health_status()

    @app.post("/sessions", status_code=201)
    def new_session(body: Input | None = None):
        return JSONResponse(register(path), status_code=201, headers={"Cache-Control": "no-store"})

    @app.post("/chat")
    def chat(body: Message, key: Key, user=Depends(identify)):
        return send(user, key, "chat", message=body.message)

    @app.post("/offers/{offer_id}/confirm")
    def confirm(offer_id: str, key: Key, body: Input | None = None, user=Depends(identify)):
        return send(user, key, "confirm", offer_id=offer_id)

    @app.post("/offers/{offer_id}/dismiss")
    def dismiss(offer_id: str, key: Key, body: Input | None = None, user=Depends(identify)):
        return send(user, key, "dismiss", offer_id=offer_id)

    @app.post("/plans/{plan_id}/{action}")
    def manage(plan_id: str, action: Literal["pause", "resume", "cancel"], key: Key,
               body: Input | None = None, user=Depends(identify)):
        return send(user, key, action, plan_id=plan_id)

    @app.get("/state")
    def state(user=Depends(identify)):
        with transaction(path, False) as db:
            return snapshot(db, user)

    @app.get("/ledger")
    def ledger(user=Depends(identify)):
        return state(user)["ledger"]

    @app.get("/events")
    def events(user=Depends(identify)):
        with transaction(path, False) as db:
            return trace(db, user)

    @app.get("/history")
    def chat_history(user=Depends(identify)):
        with transaction(path, False) as db:
            return history(db, user)

    @app.post("/demo/advance")
    def advance(body: Clock, key: Key, user=Depends(identify)):
        return send(user, key, "advance", days=body.days)

    @app.post("/demo/feed")
    def feed(body: Feed, key: Key, user=Depends(identify)):
        return send(user, key, "feed", available=body.available)

    app.mount("/assets", StaticFiles(directory=WEB))
    return app


app = create_app()

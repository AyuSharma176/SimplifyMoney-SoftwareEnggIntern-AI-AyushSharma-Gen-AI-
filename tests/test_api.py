import os
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, SkipTest
from unittest.mock import patch
from importlib.util import find_spec

if any(find_spec(mod) is None for mod in ("httpx", "fastapi", "pydantic")):
    raise SkipTest("FastAPI adapter uses optional dependencies. Local HTTP tests run separately.")

import httpx

from gold.api import create_app


class HTTPTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, AI_ENABLED="false"))
        tmp = self.enterContext(TemporaryDirectory())
        app = create_app(tmp + "/db")
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"))
        self.session = (await self.client.post("/sessions")).json()
        self.auth = {"Authorization": "Bearer " + self.session["token"]}

    async def test_envelope(self):
        c = self.client
        self.assertEqual((await c.get("/state")).status_code, 401)
        self.assertEqual((await c.post("/chat", json={"message":"gold"}, headers=self.auth)).status_code, 422)
        h = dict(self.auth, **{"Idempotency-Key": "turn1"})
        for invalid in ({"message": "   "}, {"message": "buy gold", "user_id": "other"}):
            self.assertEqual((await c.post("/chat", json=invalid, headers=h)).status_code, 422)
        self.assertEqual((await c.post("/demo/advance", json={"days": -1}, headers=h)).status_code, 422)
        for _ in range(2):
            r = await c.post("/chat", json={"message":"gold"}, headers=h)
            self.assertEqual(r.status_code, 200)
        events = await c.get("/events", headers=h)
        self.assertNotIn(self.session["token"], events.text)
        self.assertEqual(events.json()[-1]["event"], "request.replayed")
        self.assertEqual((await c.get("/ledger", headers=h)).json(), [])

    async def test_demo_clock_is_scoped(self):
        original = (await self.client.get("/state", headers=self.auth)).json()["now"][:10]
        token = (await self.client.post("/sessions")).json()["token"]
        h = {"Authorization": "Bearer " + token, "Idempotency-Key": "move"}
        await self.client.post("/demo/advance", headers=h, json={"days": 1})
        self.assertEqual((await self.client.get("/state", headers=self.auth)).json()["now"][:10], original)

    async def test_console_assets(self):
        for route in ("/", "/assets/style.css", "/assets/app.js", "/health", "/openapi.json"):
            self.assertEqual((await self.client.get(route)).status_code, 200)

    async def test_preview_dismissal_and_history(self):
        headers = dict(self.auth, **{"Idempotency-Key": "preview"})
        preview = await self.client.post("/chat", headers=headers, json={"message": "Buy gold worth 100"})
        self.assertEqual(preview.status_code, 200)
        offer = preview.json()["offer"]["id"]
        headers["Idempotency-Key"] = "dismiss"
        dismissed = await self.client.post(f"/offers/{offer}/dismiss", headers=headers, json={})
        self.assertEqual(dismissed.status_code, 200)
        headers["Idempotency-Key"] = "confirm"
        self.assertEqual((await self.client.post(f"/offers/{offer}/confirm", headers=headers)).status_code, 410)
        history = await self.client.get("/history", headers=self.auth)
        self.assertEqual(history.json()[0]["message"], "Buy gold worth 100")

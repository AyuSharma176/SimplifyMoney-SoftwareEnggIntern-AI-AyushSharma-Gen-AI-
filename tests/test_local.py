"""Exercise the local adapter over TCP without any external dependencies."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.request import urlopen

import run_local
import verify


class LocalHTTPTests(TestCase):
    @classmethod
    def setUpClass(cls):
        offline = patch.dict(os.environ, AI_ENABLED="false")
        offline.start()
        cls.addClassCleanup(offline.stop)
        tmp = TemporaryDirectory(prefix="Aurum local ")
        cls.addClassCleanup(tmp.cleanup)
        server = run_local.create_server(Path(tmp.name) / "state.sqlite", 0)
        cls.addClassCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(server.shutdown)
        cls.base = f"http://127.0.0.1:{server.server_port}"
        local = patch.object(verify, "BASE", cls.base)
        local.start()
        cls.addClassCleanup(local.stop)

    def test_dashboard(self):
        for url, match in (("/", b"Gold desk"), ("/assets/app.js", b"/sessions"),
                           ("/assets/style.css", b".vault"), ("/docs", b"API contract")):
            with urlopen(self.base + url, timeout=4) as res:
                self.assertIn(match, res.read())
        schema = verify.request("/openapi.json")
        self.assertIn("/offers/{offer_id}/confirm", schema["paths"])
        self.assertEqual(verify.request("/health")["status"], "ok")
        verify.request("/data/gold.sqlite", status=404)

    def test_input_validation_and_user_isolation(self):
        verify.request("/state", status=401)
        first = verify.request("/sessions", data={}, status=201)["token"]
        second = verify.request("/sessions", data={}, status=201)["token"]
        for path, payload in (("/chat", {"message": " "}), ("/chat", {"message": "g" * 501}),
                              ("/chat", {"message": "gold", "user_id": "u"}),
                              ("/demo/advance", {"days": True}), ("/demo/advance", {"days": -1}),
                              ("/demo/feed", {"available": "no"})):
            verify.request(path, first, payload, status=422)
        offer = verify.request("/chat", first, {"message":"Buy gold worth ₹333.33"})["offer"]
        path = "/offers/" + offer["id"] + "/confirm"
        verify.request(path, second, {}, status=404)
        verify.request(path, first, {"total": "10.00"}, status=422)
        a = verify.request(path, first, {})
        b = verify.request(path, first, {})
        self.assertEqual(a["receipt"], b["receipt"])
        self.assertEqual(len(verify.request("/ledger", first)), 1)
        self.assertEqual(verify.request("/ledger", second), [])
        self.assertEqual(verify.request("/history", first)[0]["message"], "Buy gold worth ₹333.33")
        self.assertEqual(verify.request("/history", second), [])
        self.assertNotIn(first, json.dumps(verify.request("/events", first)))

    def test_due_and_pause(self):
        token = verify.request("/sessions", data={}, status=201)["token"]
        offer = verify.request("/chat", token, {"message": "SIP ₹100 daily"})["offer"]
        pid = verify.request("/offers/" + offer["id"] + "/confirm", token, {})["plan"]["id"]
        for _ in range(2):
            verify.request("/demo/advance", token, {"days": 3}, key="days")
        verify.request("/plans/" + pid + "/pause", token, {})
        verify.request("/demo/advance", token, {"days": 1})
        self.assertEqual(verify.request("/state", token)["total"], "300.00")

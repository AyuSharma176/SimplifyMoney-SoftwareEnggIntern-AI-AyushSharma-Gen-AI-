"""Loopback-only HTTP adapter for the same service, with no third-party imports."""
import argparse
import json
import logging
import os
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

if sys.version_info < (3, 10):
    sys.exit("Aurum needs Python 3.10 or newer. Python 3.12 is recommended.")

from gold.ai.status import load_env
from gold.service import command, health_status
from gold.store import digest, history, initialize, register, snapshot, tick, trace, transaction

ROOT = Path(__file__).resolve().parent
FILES = {
    "/": ("web/index.html", "text/html"),
    "/assets/app.js": ("web/app.js", "text/javascript"),
    "/assets/style.css": ("web/style.css", "text/css"),
    "/docs": ("README.md", "text/plain"),
    "/openapi.json": ("docs/openapi.json", "application/json"),
}


class Invalid(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def parse_command(route, body):
    """Keep the validation surface explicit. Never forward arbitrary fields."""
    if route == "/chat" and set(body) == {"message"}:
        msg = body["message"]
        if isinstance(msg, str) and 0 < len(msg.strip()) <= 500:
            return "chat", {"message": msg.strip()}
    elif route == "/demo/advance" and set(body) == {"days"}:
        if type(body["days"]) is int and 0 <= body["days"] <= 366:
            return "advance", body
    elif route == "/demo/feed" and set(body) == {"available"}:
        if type(body["available"]) is bool:
            return "feed", body
    elif not body:
        match = re.fullmatch(r"/offers/([A-Za-z0-9_-]+)/(confirm|dismiss)", route)
        if match:
            return match[2], {"offer_id": match[1]}
        match = re.fullmatch(r"/plans/([A-Za-z0-9_-]+)/(pause|resume|cancel)", route)
        if match:
            return match[2], {"plan_id": match[1]}
    raise Invalid(422, "Check the request fields and types in /docs.")


class Console(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass  # Business events are logged by gold.service, without bearer headers.

    def reply(self, status, data, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def read_body(self):
        length = self.headers.get("Content-Length", "0")
        if "Transfer-Encoding" in self.headers or not re.fullmatch("[0-9]{1,6}", length):
            raise Invalid(400, "Invalid content length.")
        if int(length) > 16384:
            raise Invalid(413, "Body too large.")
        try:
            body = json.loads(self.rfile.read(int(length)).decode("utf-8")) if int(length) else {}
            if not isinstance(body, dict):
                raise ValueError()
            json.dumps(body, ensure_ascii=False).encode("utf-8")
            return body
        except (ValueError, RecursionError):
            raise Invalid(422, "Expected a JSON object.") from None

    def identify(self):
        match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]+)", self.headers.get("Authorization", ""), re.I)
        if match:
            with transaction(self.server.db, False) as db:
                row = db.execute("SELECT id FROM users WHERE token_digest=?",
                                 (digest(match[1]),)).fetchone()
                if row:
                    return row["id"]
        raise Invalid(401, "Unknown session. Select New user to start a fresh session.")

    def dispatch(self):
        route = urlsplit(self.path).path
        db_path = self.server.db
        if self.command == "GET":
            if route in FILES:
                name, mime = FILES[route]
                return 200, (ROOT / name).read_bytes(), mime
            if route == "/health":
                with transaction(db_path, False) as db:
                    db.execute("SELECT id FROM users LIMIT 1")
                return 200, health_status()
            if route not in ("/state", "/ledger", "/events", "/history"):
                raise Invalid(404, "Unknown route.")
            user = self.identify()
            with transaction(db_path, False) as db:
                if route == "/events":
                    return 200, trace(db, user)
                if route == "/history":
                    return 200, history(db, user)
                state = snapshot(db, user)
                return 200, state if route == "/state" else state["ledger"]

        body = self.read_body()
        if route == "/sessions":
            if body:
                raise Invalid(422, "Session creation accepts an empty body.")
            return 201, register(db_path)
        user = self.identify()
        key = self.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", key):
            raise Invalid(422, "Missing or invalid Idempotency-Key.")
        action, fields = parse_command(route, body)
        return command(db_path, user, key, action, **fields)

    def process(self):
        try:
            result = self.dispatch()
        except Invalid as exc:
            result = exc.status, {"message": str(exc)}
        except Exception:
            logging.exception("Local request failed")
            result = 500, {"message": "Request failed. Check the terminal and refresh the ledger."}
        try:
            self.reply(*result)
        except (ConnectionError, TimeoutError):
            pass  # A client disconnect does not invalidate a committed receipt.

    do_GET = do_POST = process


def create_server(db_path, port):
    load_env()
    initialize(db_path)
    server = ThreadingHTTPServer(("127.0.0.1", port), Console)
    server.db = db_path
    return server


def worker(path, stopped):
    while not stopped.is_set():
        try:
            tick(path)
        except Exception:
            logging.exception("Scheduler tick failed. Retrying in 15 seconds.")
        stopped.wait(15)


def main():
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action=argparse.BooleanOptionalAction, default=False,
                        help="Open the dashboard in your browser.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    args = parser.parse_args()
    path = Path(os.getenv("GOLD_DB", str(ROOT / "data" / "gold.sqlite")))
    try:
        server = create_server(path, args.port)
    except OSError as exc:
        sys.exit(f"Could not start on port {args.port}. {exc}\nTry python run_local.py --port 8010 --open")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Aurum is running at {url}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
        stopped = threading.Event()
        job = threading.Thread(target=worker, args=(path, stopped), daemon=True)
        job.start()
        if args.open:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stopped.set()
            job.join(timeout=5)


if __name__ == "__main__":
    main()

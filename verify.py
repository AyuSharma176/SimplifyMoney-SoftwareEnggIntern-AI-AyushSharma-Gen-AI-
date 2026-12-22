"""Verify a running server, or pass --fresh for an isolated offline TCP server."""
import argparse
import json
import os
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = os.environ.get("GOLD_URL", "http://127.0.0.1:8000")


def request(path, token="", data=None, key=None, status=200):
    headers = {"Content-Type": "application/json", "Idempotency-Key": key or uuid.uuid4().hex}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(BASE + path, None if data is None else json.dumps(data).encode(), headers)
    try:
        res = urlopen(req, timeout=12)
    except HTTPError as exc:
        res = exc
    with res:
        result = json.load(res)
        assert res.status == status, (path, res.status, result)
        return result


def main():
    print("Health", request("/health"))
    session = request("/sessions", data={}, status=201)
    print("User", session["user_id"])

    def api(path, data=None, **kwargs):
        return request(path, session["token"], data, **kwargs)

    def ask(text, **kwargs):
        return api("/chat", {"message": text}, **kwargs)

    assert api("/state")["rate"] == "8000.00"
    ask("I want to invest 5000")
    assert "start" in ask("Monthly SIP")["message"].lower()
    draft = ask("From next month")["offer"]
    assert draft["every"] == "monthly" and draft["total"] == "5000.00"
    api("/offers/" + draft["id"] + "/dismiss", {})
    api("/offers/" + draft["id"] + "/confirm", {}, status=410)
    assert api("/state")["plans"] == []
    print("Follow-up and dismissal passed.")
    q = ask("How much gold can I buy for 500 rupees?")
    print("Answer", q["message"])
    assert q["estimate"]["grams"] == "0.0607" and api("/ledger") == []
    quote = ask("Buy gold worth 333.33 rupees", key="once")
    assert quote == ask("Buy gold worth 333.33 rupees", key="once")
    ask("yes")
    assert api("/ledger") == []
    url = "/offers/" + quote["offer"]["id"] + "/confirm"
    other = request("/sessions", data={}, status=201)
    request(url, other["token"], {}, status=404)
    assert request("/history", other["token"]) == []
    receipt = api(url, {})
    assert api(url, {}) == receipt and len(api("/ledger")) == 1
    print("Purchase", receipt["message"], "Retry returned the same receipt.")
    plan = ask("SIP of Rs 100 daily")["offer"]["id"]
    assert plan == ask("SIP of Rs 100 daily")["offer"]["id"]
    api("/offers/" + plan + "/confirm", {})
    print("Plan", plan, "daily, INR 100.00")
    for _ in range(3):
        tx, = api("/demo/advance", {"days": 1})["posted"]
        print("Instalment", tx["due"], tx["total"], tx["grams"], tx["id"])
    assert not api("/demo/advance", {"days": 0})["posted"]
    assert api("/state")["total"] == "633.33"
    assert ask("Pause my SIP")["plan"]["status"] == "paused"
    assert not api("/demo/advance", {"days": 1})["posted"]
    api("/plans/" + plan + "/resume", {})
    api("/demo/feed", {"available": False})
    assert api("/state")["rate"] is None
    ask("What is the current price of gold", status=503)
    assert not api("/demo/advance", {"days": 1})["posted"]
    assert len(api("/demo/feed", {"available": True})["posted"]) == 1
    api("/plans/" + plan + "/cancel", {})
    assert not api("/demo/advance", {"days": 2})["posted"]
    print("Passed pause, resume, outage, recovery and cancellation.")
    events = api("/events")
    expected = {"session.created", "chat.routed", "offer.dismissed", "offer.confirmed", "purchase.posted",
                "confirmation.replayed", "plan.created", "plan.paused", "plan.resumed", "plan.cancelled",
                "price.unavailable", "instalment.deferred", "price.restored"}
    assert expected <= {e["event"] for e in events}
    assert all(e["user_id"] == session["user_id"] and e["request_id"] for e in events)
    transcript = api("/history")
    assert transcript[0]["message"] == "I want to invest 5000" and len(transcript) >= 8
    for e in events:
        if e["event"] in ("request.received", "request.finished", "chat.routed"):
            continue
        print(e["seq"], e["at"][:10], e["event"], e.get("receipt", {}).get("id", ""))
    state = api("/state")
    assert len(state["ledger"]) == 5 and state["total"] == "733.33"
    print("PASS | 1 purchase + 3 scheduled + 1 recovered = INR 733.33")


def fresh():
    from run_local import create_server

    global BASE
    previous_base = BASE
    previous_ai = os.environ.get("AI_ENABLED")
    os.environ["AI_ENABLED"] = "false"
    try:
        with TemporaryDirectory(prefix="aurum-verify-") as tmp:
            with create_server(Path(tmp) / "verify.sqlite", 0) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                BASE = f"http://127.0.0.1:{server.server_port}"
                try:
                    main()
                finally:
                    server.shutdown()
                    thread.join()
    finally:
        BASE = previous_base
        if previous_ai is None:
            os.environ.pop("AI_ENABLED", None)
        else:
            os.environ["AI_ENABLED"] = previous_ai


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh", action="store_true", help="Use an ephemeral offline TCP server and database.")
    (fresh if parser.parse_args().fresh else main)()

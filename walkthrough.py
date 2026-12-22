"""Capture a small, readable HTTP session. Run after starting the server."""
from verify import request


def chapter(name):
    print("\n## " + name, flush=True)


def main():
    chapter("Ask a question")
    health = request("/health")
    print("AI status         ", health["model_provider"], health["model_status"])
    session = request("/sessions", data={}, status=201)
    print("POST /sessions    ", session["user_id"])

    def call(path, data=None, **kwargs):
        return request(path, session["token"], data, **kwargs)

    def ask(message, **kwargs):
        print("POST /chat        ", message)
        r = call("/chat", {"message": message}, **kwargs)
        print("Intent            ", r.get("intent", ""))
        return r

    answer = ask("How much gold can I buy for 500 rupees?")
    print("Estimate          ", answer["message"].split(" Would")[0])
    routed = [e for e in call("/events") if e["event"] == "chat.routed"][-1]
    print("Intent source     ", routed["source"], routed.get("provider_status", ""))
    print("GET /ledger       ", call("/ledger"))
    assert not call("/ledger")

    chapter("Confirm one order")
    order = ask("Buy gold worth 333.33 rupees")
    ask("yes")
    assert not call("/ledger")
    print("Review expires    ", order["offer"]["expires"], "(chat 'yes' posted nothing)")
    path = "/offers/" + order["offer"]["id"] + "/confirm"
    print("POST", path)
    first = call(path, {})["receipt"]
    print("Receipt           ", first["id"], "  INR", first["total"], " /", first["grams"], "g")
    second = call(path, {})["receipt"]
    assert first == second
    print("Repeated confirm  ", second["id"])
    print("Ledger entries    ", len(call("/ledger")))
    assert len(call("/ledger")) == 1

    chapter("Schedule a daily SIP")
    preview = ask("SIP of Rs 100 daily")["offer"]
    url = "/offers/" + preview["id"] + "/confirm"
    print("POST", url)
    plan = call(url, {})["plan"]
    print("Plan              ", plan["id"])
    print("Frequency         ", plan["every"], "/ INR", plan["amount"])
    print("First due         ", plan["next_due"], " IST")
    print("Status            ", plan["status"])

    chapter("Run three instalments")
    for _ in range(3):
        print("POST /demo/advance    +1 day")
        tx, = call("/demo/advance", {"days": 1})["posted"]
        print("  ", tx["due"], "  INR", tx["total"], " ", tx["grams"], "g  ", tx["id"])
    assert not call("/demo/advance", {"days": 0})["posted"]
    s = call("/state")
    print("GET /state       ", len(s["ledger"]), "entries  /  INR", s["total"], " / ", s["grams"], "g")
    assert len(s["ledger"]) == 4 and s["total"] == "633.33"

    chapter("Read one user’s log")
    events = call("/events")
    print("GET /events    ", session["user_id"], "  /  sorted by sequence")
    for e in events:
        assert e["user_id"] == session["user_id"]
        name = e["event"]
        if name in ("chat.routed", "offer.confirmed", "purchase.posted", "instalment.posted",
                    "plan.created", "confirmation.replayed"):
            detail = e.get("intent") or e.get("receipt", {}).get("id") or e.get("plan_id") or e.get("offer_id")
            print(f" {e['seq']:02}   {e['at']}   {name:<23} {e['request_id']}  {detail}")
    print("Chat turns        ", len(call("/history")))

    chapter("Recover a missed price")
    call("/demo/feed", {"available": False})
    q = ask("What is the current price of gold", status=503)
    print("503               ", q["message"])
    assert not call("/demo/advance", {"days": 1})["posted"]
    print("Price offline     ", len(call("/ledger")), "ledger entries")
    recovered, = call("/demo/feed", {"available": True})["posted"]
    print("Price restored    ", recovered["id"], "due", recovered["due"])
    for action in ["pause", "resume", "cancel"]:
        print("POST /plans/.../" + action, " -> ", call("/plans/" + plan["id"] + "/" + action, {})["plan"]["status"])
        if action == "pause":
            assert not call("/demo/advance", {"days": 1})["posted"]
    assert not call("/demo/advance", {"days": 1})["posted"]


if __name__ == "__main__":
    main()

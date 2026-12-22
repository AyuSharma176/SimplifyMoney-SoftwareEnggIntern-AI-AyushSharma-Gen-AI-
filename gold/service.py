"""Explicit offer confirmation is the only path from chat into an order."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal

from .ai.status import provider_status
from .chat import interpret
from .domain import breakdown, following, money, paise
from .privacy import redact
from .store import (clock, digest, display_plan, encode, event, expire_offers, get_user,
                    post, price, save_turn, settle, snapshot, transaction, uid)

CONTEXT_TTL = timedelta(minutes=30)


def health_status():
    status = provider_status()
    observed = {"unverified": "configured", "unavailable": "fallback"}
    return dict(status="ok", mode="simulation", model_configured=status["configured"],
                model_status=observed.get(status["availability"], status["availability"]),
                model_provider=status["provider"], model=status["model"])


def replay(db, user, key, payload, command_fields):
    row = db.execute("SELECT * FROM requests WHERE user_id=? AND key=?", (user, key)).fetchone()
    if row is None:
        return None
    now = clock(get_user(db, user))
    if row["command"] != payload:
        event(db, user, now, key, "request.conflict", rejected=command_fields)
        return 409, {"message": "This key belongs to another request. Use a fresh key."}
    event(db, user, now, key, "request.replayed")
    return row["code"], json.loads(row["response"])


def conversation(db, user):
    row = get_user(db, user)
    now = clock(row)
    context = row["context"] if row["context_at"] and (
        datetime.now(now.tzinfo) - datetime.fromisoformat(row["context_at"]) < CONTEXT_TTL
    ) else ""
    return now.date(), context


def command(path, user, key, op, **values):
    command_fields = dict(op=op, **values)
    fingerprint = {}
    if op == "chat":
        message = redact(values["message"])
        command_fields["message"] = message
        if message != values["message"]:
            fingerprint["redacted_message_digest"] = digest(values["message"])
    payload = encode({**command_fields, **fingerprint})

    for attempt in range(3):
        turn, context = None, None
        if op == "chat":
            with transaction(path, write=False) as db:
                context = conversation(db, user)
                seen = db.execute("SELECT 1 FROM requests WHERE user_id=? AND key=?", (user, key)).fetchone()
            # Release the read transaction before a potentially slow provider call.
            if not seen:
                turn = interpret(message, *context)
        with transaction(path) as db:
            if cached := replay(db, user, key, payload, command_fields):
                return cached
            changed = op == "chat" and context != conversation(db, user)
            if changed and attempt < 2:
                continue
            u = get_user(db, user)
            now = clock(u)
            event(db, user, now, key, "request.received", command=command_fields)
            expire_offers(db, user, now, key)
            if changed:
                response = 409, {"message": "Context changed. Please send the full request again."}
            elif op == "chat":
                event(db, user, now, key, "chat.routed", intent=turn.intent, source=turn.source,
                      provider=turn.provider, provider_status=turn.provider_status, language=turn.language)
                if turn.changed_terms:
                    supersede(db, user, now, key)
                response = chat(db, u, now, key, turn)
                if response[0] < 500 or turn.changed_terms:
                    update_context(db, user, now, turn.context)
            elif op == "confirm":
                response = confirm(db, u, now, key, values["offer_id"])
            elif op == "dismiss":
                response = dismiss(db, user, now, key, values["offer_id"])
            elif op in ("pause", "resume", "cancel"):
                response = manage(db, u, now, key, op, values["plan_id"])
            else:
                response = demo(db, u, now, key, op, values)
            code, body = response
            if op == "chat":
                save_turn(db, user, key, now.isoformat(), message, code, body)
            event(db, user, clock(get_user(db, user)), key, "request.finished", status=code, response=body)
            if code < 500:
                db.execute("INSERT INTO requests VALUES(?,?,?,?,?)", (user, key, payload, code, encode(body)))
            return response


def update_context(db, user, now, context):
    db.execute("UPDATE users SET context=?,context_at=? WHERE id=?",
               (context, datetime.now(now.tzinfo).isoformat(), user))


def supersede(db, user, now, req, kind=None):
    rows = db.execute("""SELECT id FROM offers WHERE user_id=? AND status='pending'
                         AND (? IS NULL OR kind=?)""", (user, kind, kind)).fetchall()
    for row in rows:
        db.execute("UPDATE offers SET status='superseded' WHERE id=?", (row["id"],))
        event(db, user, now, req, "offer.superseded", offer_id=row["id"])


def chat(db, u, now, req, turn):
    kind = turn.intent
    if kind in ("pause", "resume", "cancel"):
        return manage(db, u, now, req, kind)
    if kind == "dismiss":
        return dismiss(db, u["id"], now, req)
    if kind in ("portfolio", "transactions", "active_sips"):
        state = snapshot(db, u["id"])
        if kind == "portfolio":
            message = f"Your simulated portfolio holds {state['grams']} g. Total posted investment is ₹{state['total']}."
        elif kind == "transactions":
            message = f"Your ledger has {len(state['ledger'])} posted transaction(s). Open Ledger for receipts."
        else:
            count = sum(p["status"] == "active" for p in state["plans"])
            message = f"You have {count} active SIP(s). Open SIP plans for details."
        return 200, dict(intent=kind, message=message)
    if kind not in ("quote", "estimate", "price", "plan"):
        return 200, dict(intent=kind, message=turn.text)
    if kind == "plan":
        s = turn.plan
        details = dict(kind=kind, total=money(turn.amount), every=s.every, first=s.first.isoformat(),
                       anchor=s.anchor)
        label = f"₹{details['total']} {s.every} starting {s.first} IST. Each instalment uses its own rate."
        if s.every == "monthly" and s.anchor > 28:
            label += f" Short months use their last day, then return to day {s.anchor}."
    else:
        try:
            rate = price(u)
        except ConnectionError:
            return unavailable(db, u["id"], now, req, kind)
        if kind == "price":
            return 200, dict(intent=kind, message=f"Simulated price ₹{money(rate)}/g before GST.")
        parts = breakdown(turn.amount, rate)
        label = (f"₹{parts['total']} buys {parts['grams']} g at ₹{parts['rate']}/g. "
                 f"Gold ₹{parts['gold_value']} + GST ₹{parts['gst']}.")
        if kind == "estimate":
            return 200, dict(intent=kind, estimate=parts, message=label + " Would you like to review an order?")
        details = dict(kind=kind, **parts)
    previous = db.execute("""SELECT * FROM offers WHERE user_id=? AND details=?
                           AND status IN ('pending','confirmed') AND expires>? ORDER BY rowid DESC LIMIT 1""",
                          (u["id"], encode(details), now.isoformat())).fetchone()
    if previous and previous["result"]:
        return 200, dict(intent="duplicate", message="Already confirmed. No new order.",
                         original=json.loads(previous["result"]))
    if previous:
        offer_id, expires = previous["id"], previous["expires"]
    else:
        supersede(db, u["id"], now, req, kind)
        offer_id, expires = uid("offer"), (now + timedelta(minutes=5)).isoformat()
        db.execute("INSERT INTO offers(id,user_id,kind,details,expires) VALUES(?,?,?,?,?)",
                   (offer_id, u["id"], kind, encode(details), expires))
    offer = dict(id=offer_id, expires=expires, **details)
    event(db, u["id"], now, req, "offer.reused" if previous else "offer.created", offer=offer)
    return 200, dict(intent=kind, offer=offer,
                     message=(turn.text + " " + label).strip() + " Review before confirming. Valid for five minutes.")


def unavailable(db, user, now, req, operation, **detail):
    event(db, user, now, req, "price.unavailable", operation=operation, **detail)
    return 503, dict(intent="unavailable", message="Price unavailable. Nothing posted. Please retry when the feed returns.")


def dismiss(db, user, now, req, oid=None):
    if oid is None:
        row = db.execute("""SELECT * FROM offers WHERE user_id=? AND status='pending'
                            ORDER BY rowid DESC LIMIT 1""", (user,)).fetchone()
        if not row:
            return 200, dict(intent="dismiss", message="You have no pending preview to dismiss.")
    else:
        row = db.execute("SELECT * FROM offers WHERE id=? AND user_id=?", (oid, user)).fetchone()
        if not row:
            return 404, {"message": "Offer not found."}
    if row["status"] == "pending":
        db.execute("UPDATE offers SET status='dismissed' WHERE id=?", (row["id"],))
        event(db, user, now, req, "offer.dismissed", offer_id=row["id"])
        update_context(db, user, now, "")
    elif row["status"] == "confirmed":
        return 409, {"message": "This preview was already confirmed."}
    return 200, dict(intent="dismiss", offer_id=row["id"], message="Preview closed.")


def confirm(db, u, now, req, oid):
    user = u["id"]
    row = db.execute("SELECT * FROM offers WHERE id=? AND user_id=?", (oid, user)).fetchone()
    if not row:
        return 404, {"message": "Offer not found."}
    if row["result"]:
        result = json.loads(row["result"])
        event(db, user, now, req, "confirmation.replayed", offer_id=oid,
              transaction_id=result.get("receipt", {}).get("id"), plan_id=result.get("plan", {}).get("id"))
        return 200, result
    d = json.loads(row["details"])
    if row["status"] != "pending":
        return 410, {"message": "This preview is closed. Please request a fresh preview."}
    amount = paise(d["total"])
    if row["kind"] == "quote":
        try:
            price(u)
        except ConnectionError:
            return unavailable(db, user, now, req, "confirm", offer_id=oid)
        event(db, user, now, req, "offer.confirmed", offer_id=oid, offer_kind=row["kind"])
        receipt = post(db, user, now, req, amount, int(Decimal(d["rate"]) * 100), quote_id=oid)
        result = dict(message=f"Recorded {receipt['grams']} g for ₹{d['total']}.", receipt=receipt)
    else:
        match = db.execute("""SELECT * FROM plans WHERE user_id=? AND status!='cancelled'
            AND amount=? AND every=? AND (every!='monthly' OR anchor=?) AND (
              every='monthly' OR (every='weekly' AND strftime('%w',next_due)=strftime('%w',?))
              OR every='daily')""",
            (user, amount, d["every"], d["anchor"], d["first"])).fetchone()
        if match:
            return 409, dict(message="A matching SIP already exists. Manage that plan instead.",
                             plan=display_plan(match))
        event(db, user, now, req, "offer.confirmed", offer_id=oid, offer_kind=row["kind"])
        db.execute("""INSERT INTO plans(id,user_id,amount,every,anchor,next_due,status)
                      VALUES(?,?,?,?,?,?,'active')""", (oid, user, amount, d["every"], d["anchor"], d["first"]))
        event(db, user, now, req, "plan.created", plan_id=oid, terms=d)
        receipts = settle(db, u, now, req)
        plan = db.execute("SELECT * FROM plans WHERE id=?", (oid,)).fetchone()
        result = dict(message="SIP created. You can pause or cancel it under Plans.",
                      plan=display_plan(plan), posted=receipts)
    db.execute("UPDATE offers SET status='confirmed', result=? WHERE id=?", (encode(result), oid))
    return 200, result


def manage(db, u, now, req, action, pid=None):
    rows = db.execute("SELECT * FROM plans WHERE user_id=?", (u["id"],)).fetchall()
    if pid is not None:
        rows = [r for r in rows if r["id"] == pid]
        if not rows:
            return 404, {"message": "Plan not found."}
    else:
        rows = [r for r in rows if r["status"] != "cancelled"]
        if len(rows) != 1:
            text = "Choose a specific SIP under Plans." if rows else "You have no current SIP."
            return 200, dict(intent="manage", message=text, choices=[display_plan(r) for r in rows])
    plan = rows[0]
    target = {"pause": "paused", "cancel": "cancelled", "resume": "active"}[action]
    if plan["status"] == "cancelled" and target != "cancelled":
        return 409, {"message": "A cancelled plan cannot be changed."}
    if plan["status"] != target:
        due = date.fromisoformat(plan["next_due"])
        if action == "resume":
            while due <= now.date():
                due = following(due, plan["every"], plan["anchor"])
        db.execute("UPDATE plans SET status=?, next_due=?,retry_at=NULL WHERE id=?",
                   (target, due.isoformat(), plan["id"]))
        event(db, u["id"], now, req, "plan." + ("resumed" if target == "active" else target),
              plan_id=plan["id"], next_due=due.isoformat())
    updated = db.execute("SELECT * FROM plans WHERE id=?", (plan["id"],)).fetchone()
    return 200, dict(intent=action, plan=display_plan(updated), message=f"Your SIP is {target}.")


def demo(db, u, now, req, op, values):
    if op == "advance":
        if u["offset_days"] + values["days"] > 3660:
            return 400, {"message": "Demo time is limited to ten years."}
        db.execute("UPDATE users SET offset_days=offset_days+? WHERE id=?", (values["days"], u["id"]))
    elif op == "feed":
        db.execute("UPDATE users SET available=? WHERE id=?", (values["available"], u["id"]))
        if values["available"]:
            db.execute("UPDATE plans SET retry_at=NULL WHERE user_id=?", (u["id"],))
    else:
        raise ValueError("Unknown action")
    u = get_user(db, u["id"])
    now = clock(u)
    expire_offers(db, u["id"], now, req)
    if op == "feed":
        event(db, u["id"], now, req, "price.restored" if u["available"] else "price.disabled")
    receipts = settle(db, u, now, req)
    return 200, dict(now=now.isoformat(), posted=receipts, available=bool(u["available"]),
                     message=f"Processed {len(receipts)} due instalment(s).")

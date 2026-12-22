"""One transaction for a command, its ledger writes, response and audit trail."""
import hashlib
import json
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .domain import breakdown, following, grams, money
from .privacy import redact

IST = timezone(timedelta(hours=5, minutes=30))


def uid(prefix):
    return prefix + "_" + secrets.token_hex(10)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False)


def instant():
    return datetime.now(IST).replace(microsecond=0)


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
    with transaction(path) as db:
        if "context_at" not in {r["name"] for r in db.execute("PRAGMA table_info(users)")}:
            db.execute("ALTER TABLE users ADD COLUMN context_at TEXT")
            migrate_history(db)


def migrate_history(db):
    """Keep existing local chat transcripts when upgrading the original schema."""
    requests = {}
    events = db.execute("""SELECT * FROM events WHERE kind IN ('request.received','request.finished')
                           ORDER BY seq""")
    for row in events:
        key = row["user_id"], row["request_id"]
        detail = json.loads(row["detail"])
        if row["kind"] == "request.received":
            command = detail.get("command", {})
            if command.get("op") == "chat":
                requests[key] = (row["at"], command["message"])
        elif key in requests:
            at, message = requests.pop(key)
            save_turn(db, *key, at, message, detail["status"], detail["response"])


@contextmanager
def transaction(path, write=True):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def event(db, user, now, req, kind, **detail):
    db.execute("INSERT INTO events(user_id,at,request_id,kind,detail) VALUES(?,?,?,?,?)",
               (user, now.isoformat(), redact(req), kind, encode(detail)))


def save_turn(db, user, req, at, message, status, response):
    db.execute("""INSERT INTO chat_turns(user_id,request_id,at,message,status,response)
                  VALUES(?,?,?,?,?,?)""", (user, redact(req), at, redact(message), status, encode(response)))


def history(db, user):
    rows = db.execute("SELECT * FROM chat_turns WHERE user_id=? ORDER BY sequence DESC LIMIT 100", (user,))
    return [dict(message=r["message"], response=json.loads(r["response"]), at=r["at"],
                 request_id=r["request_id"], status=r["status"]) for r in reversed(rows.fetchall())]


def register(path):
    token, user = secrets.token_urlsafe(32), uid("u")
    with transaction(path) as db:
        db.execute("INSERT INTO users(id,token_digest) VALUES (?,?)", (user, digest(token)))
        event(db, user, instant(), uid("session"), "session.created")
    return {"token": token, "user_id": user}


def clock(row):
    return instant() + timedelta(days=row["offset_days"])


def get_user(db, user):
    return db.execute("SELECT * FROM users WHERE id=?", (user,)).fetchone()


def trace(db, user):
    events = []
    for row in db.execute("SELECT * FROM events WHERE user_id=? ORDER BY seq", (user,)):
        detail = json.loads(row["detail"])
        for field in ("command", "rejected"):
            if "message" in detail.get(field, {}):
                detail[field]["message"] = redact(detail[field]["message"])
        events.append(dict(seq=row["seq"], at=row["at"], user_id=user, request_id=redact(row["request_id"]),
                           event=row["kind"], **detail))
    return events


def display_plan(r):
    return dict(id=r["id"], amount=money(r["amount"]), every=r["every"], anchor=r["anchor"],
                next_due=r["next_due"] if r["status"] == "active" else None,
                status=r["status"], retry_at=r["retry_at"])


def display_receipt(r):
    return dict(id=r["id"], posted_at=r["posted_at"], plan_id=r["plan_id"], due=r["due"],
                quote_id=r["quote_id"], total=money(r["amount"]), grams=grams(r["units"]),
                gold_value=money(r["amount"]-r["gst"]), rate=money(r["rate"]), gst=money(r["gst"]),
                type="sip" if r["plan_id"] else "purchase", status="posted")


def snapshot(db, user):
    u = get_user(db, user)
    now = clock(u)
    plans = db.execute("""SELECT plans.*, (SELECT COUNT(*) FROM ledger WHERE plan_id=plans.id) AS completed
                          FROM plans WHERE user_id=? ORDER BY rowid DESC""", (user,))
    rows = db.execute("SELECT * FROM ledger WHERE user_id=? ORDER BY rowid DESC", (user,)).fetchall()
    offers = db.execute("""SELECT * FROM offers WHERE user_id=? AND status='pending'
                           AND expires>? ORDER BY rowid DESC""", (user, now.isoformat()))
    try:
        rate = money(price(u))
    except ConnectionError:
        rate = None
    pending = [dict(id=r["id"], expires=r["expires"], **json.loads(r["details"])) for r in offers]
    pending = [o for o in pending if o.get("first", "9999") >= now.date().isoformat()]
    return dict(user_id=user, now=now.isoformat(), price_available=rate is not None, rate=rate,
                total=money(sum(r["amount"] for r in rows)), grams=grams(sum(r["units"] for r in rows)),
                plans=[dict(display_plan(r), completed=r["completed"]) for r in plans],
                ledger=[display_receipt(r) for r in rows], pending=pending)


def expire_offers(db, user, now, req):
    rows = db.execute("""SELECT id,details,expires FROM offers WHERE user_id=? AND status='pending'""", (user,))
    for row in rows.fetchall():
        if row["expires"] <= now.isoformat() or json.loads(row["details"]).get("first", "9999") < now.date().isoformat():
            db.execute("UPDATE offers SET status='expired' WHERE id=?", (row["id"],))
            event(db, user, now, req, "offer.expired", offer_id=row["id"])


def post(db, user, now, req, total, rate, *, quote_id=None, plan_id=None, due=None):
    parts = breakdown(total, rate)
    entry = uid("tx")
    db.execute("""INSERT INTO ledger(id,user_id,posted_at,quote_id,plan_id,due,amount,units,rate,gst)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""",
               (entry, user, now.isoformat(), quote_id, plan_id, due, total,
                int(Decimal(parts["grams"]) * 10000), rate, int(Decimal(parts["gst"]) * 100)))
    row = db.execute("SELECT * FROM ledger WHERE id=?", (entry,)).fetchone()
    receipt = display_receipt(row)
    event(db, user, now, req, "instalment.posted" if plan_id else "purchase.posted", receipt=receipt)
    return receipt


def price(u):
    # A deterministic feed with the same failure path as a missing external quote.
    if not u["available"]:
        raise ConnectionError("Price unavailable")
    return 800000


def settle(db, u, now, req):
    """One row per logical due date. Retry a failed day without moving the cursor."""
    plans = db.execute("""SELECT * FROM plans WHERE user_id=? AND status='active'
                       AND next_due<=? AND (retry_at IS NULL OR retry_at<=?) ORDER BY next_due,id""",
                       (u["id"], now.date().isoformat(), now.isoformat())).fetchall()
    receipts = []
    for plan in plans:
        due = date.fromisoformat(plan["next_due"])
        while due <= now.date():
            try:
                rate = price(u)
            except ConnectionError:
                retry = (now + timedelta(minutes=1)).isoformat()
                db.execute("UPDATE plans SET retry_at=? WHERE id=?", (retry, plan["id"]))
                event(db, u["id"], now, req, "instalment.deferred", reason="price unavailable",
                      plan_id=plan["id"], due=due.isoformat(), retry_at=retry)
                break
            receipts.append(post(db, u["id"], now, req, plan["amount"], rate,
                                 plan_id=plan["id"], due=due.isoformat()))
            due = following(due, plan["every"], plan["anchor"])
            db.execute("UPDATE plans SET next_due=?, retry_at=NULL WHERE id=?",
                       (due.isoformat(), plan["id"]))
    return receipts


def tick(path):
    with transaction(path, write=False) as db:
        users = [r["user_id"] for r in db.execute("""SELECT user_id FROM plans WHERE status='active'
                                                  UNION SELECT user_id FROM offers WHERE status='pending'""")]
    for user in users:
        with transaction(path) as db:
            u = get_user(db, user)
            now, req = clock(u), uid("worker")
            expire_offers(db, user, now, req)
            settle(db, u, now, req)

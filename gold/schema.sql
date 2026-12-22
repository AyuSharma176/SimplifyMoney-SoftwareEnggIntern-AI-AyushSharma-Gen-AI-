CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, token_digest TEXT NOT NULL UNIQUE, context TEXT NOT NULL DEFAULT '', context_at TEXT,
    offset_days INTEGER NOT NULL DEFAULT 0, available INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS offers (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL, details TEXT NOT NULL, expires TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', result TEXT
);
CREATE INDEX IF NOT EXISTS open_offers ON offers(user_id,status,expires);
CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY REFERENCES offers(id), user_id TEXT NOT NULL REFERENCES users(id),
    amount INTEGER NOT NULL CHECK(amount>0), every TEXT NOT NULL,
    anchor INTEGER NOT NULL CHECK(anchor BETWEEN 1 AND 31), next_due TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','paused','cancelled')),
    retry_at TEXT
);
CREATE INDEX IF NOT EXISTS dates ON plans(user_id,status,next_due);
CREATE TABLE IF NOT EXISTS ledger (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), posted_at TEXT NOT NULL,
    quote_id TEXT UNIQUE REFERENCES offers(id), plan_id TEXT REFERENCES plans(id),
    due TEXT, amount INTEGER NOT NULL CHECK(amount>0), units INTEGER NOT NULL CHECK(units>0),
    rate INTEGER NOT NULL, gst INTEGER NOT NULL,
    CHECK((quote_id IS NULL AND plan_id IS NOT NULL AND due IS NOT NULL)
       OR (quote_id IS NOT NULL AND plan_id IS NULL AND due IS NULL)),
    UNIQUE(plan_id,due)
);
CREATE INDEX IF NOT EXISTS receipts ON ledger(user_id);
CREATE TABLE IF NOT EXISTS requests (
    user_id TEXT NOT NULL REFERENCES users(id), key TEXT NOT NULL,
    command TEXT NOT NULL, code INTEGER NOT NULL, response TEXT NOT NULL,
    PRIMARY KEY(user_id,key)
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    at TEXT NOT NULL, request_id TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS timeline ON events(user_id,seq);
CREATE TABLE IF NOT EXISTS chat_turns (
    sequence INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    request_id TEXT NOT NULL, at TEXT NOT NULL, message TEXT NOT NULL,
    status INTEGER NOT NULL, response TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_history ON chat_turns(user_id,sequence);

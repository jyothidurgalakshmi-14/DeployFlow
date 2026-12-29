PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE NOT NULL, email TEXT UNIQUE COLLATE NOCASE NOT NULL,
 full_name TEXT NOT NULL, phone TEXT NOT NULL, organization TEXT NOT NULL, department TEXT NOT NULL,
 city TEXT NOT NULL, state TEXT NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('ADMIN','USER')), created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 sid_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id), mode TEXT NOT NULL CHECK(mode IN ('LOCAL','JENKINS')),
 title TEXT NOT NULL, demo_failure INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
 created_at INTEGER NOT NULL, started_at INTEGER, finished_at INTEGER, queue_id INTEGER, build_number INTEGER,
 commit_sha TEXT, log TEXT NOT NULL DEFAULT '', error TEXT, total_tests INTEGER, failed_tests INTEGER,
 skipped_tests INTEGER, deployed_url TEXT
);
CREATE TABLE IF NOT EXISTS stages (
 run_id TEXT REFERENCES runs(id) ON DELETE CASCADE, ordinal INTEGER NOT NULL, name TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'PENDING', detail TEXT NOT NULL DEFAULT '', started_at INTEGER, finished_at INTEGER,
 PRIMARY KEY(run_id,ordinal)
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT REFERENCES users(id), event TEXT NOT NULL,
 detail TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_owner_idx ON runs(owner_id,created_at);
CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS audit_actor_idx ON audit(actor_id,created_at);

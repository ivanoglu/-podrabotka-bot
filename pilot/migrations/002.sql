BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS source_candidates(
 domain TEXT PRIMARY KEY, origin TEXT NOT NULL, found INTEGER NOT NULL,
 risk TEXT NOT NULL, next_check INTEGER NOT NULL, attempts INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS pending_candidates ON source_candidates(next_check);
CREATE TABLE IF NOT EXISTS signals(
 kind TEXT, source TEXT, job INTEGER, version INTEGER, ts INTEGER,
 PRIMARY KEY(kind,job,version));
CREATE TABLE IF NOT EXISTS risk_assessments(
 source TEXT, ts INTEGER, state TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS reports(day INTEGER PRIMARY KEY, summary TEXT);
CREATE TABLE IF NOT EXISTS preferences(uid INTEGER PRIMARY KEY REFERENCES users ON DELETE CASCADE,
 adapt INTEGER DEFAULT 0, owner_report INTEGER DEFAULT 0);
CREATE VIEW IF NOT EXISTS subscriptions AS SELECT uid,premium,trial FROM users;
CREATE VIEW IF NOT EXISTS categories AS SELECT category,count(*) n FROM opportunities GROUP BY category;
CREATE VIEW IF NOT EXISTS earnings AS SELECT uid,job,actual,ts FROM task_results WHERE status='Получено';
CREATE VIEW IF NOT EXISTS promotions AS SELECT * FROM opportunities WHERE json_extract(data,'$.promo_type')='money';
PRAGMA user_version=2;
COMMIT;

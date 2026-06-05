PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY,
    source_digest TEXT NOT NULL,
    loaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS observations (
    slot TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision>0),
    batch INTEGER NOT NULL REFERENCES batches,
    casual INTEGER NOT NULL CHECK(casual>=0),
    registered INTEGER NOT NULL CHECK(registered>=0),
    cnt INTEGER NOT NULL CHECK(cnt=casual+registered),
    workingday INTEGER NOT NULL CHECK(workingday IN (0,1)),
    PRIMARY KEY(slot, revision)
);
CREATE TABLE IF NOT EXISTS audit (
    batch INTEGER NOT NULL REFERENCES batches,
    line INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('inserted','corrected','replayed','rejected')),
    slot TEXT,
    revision INTEGER,
    reason TEXT,
    raw TEXT,
    PRIMARY KEY(batch,line),
    FOREIGN KEY(slot, revision) REFERENCES observations(slot, revision)
);
CREATE VIEW IF NOT EXISTS current_hour AS
SELECT o.* FROM observations o
JOIN (SELECT slot, MAX(revision) AS revision FROM observations GROUP BY slot)
USING(slot, revision);

CREATE VIEW IF NOT EXISTS daily AS
SELECT substr(slot,1,10) AS day, SUM(cnt) AS rides,
       COUNT(*) AS reported_hours, 24-COUNT(*) AS missing_hours
FROM current_hour GROUP BY day;

CREATE VIEW IF NOT EXISTS batch_summary AS
SELECT batch, status, COUNT(*) AS rows FROM audit GROUP BY batch,status;

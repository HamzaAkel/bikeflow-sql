"""Versioned ingestion of UCI bike counts with row-level provenance."""
import argparse
import csv
import hashlib
import io
import json
from datetime import date
from pathlib import Path
import sqlite3
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
REQUIRED = {"dteday", "hr", "casual", "registered", "cnt", "workingday"}


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
    return db


def parse(row):
    if None in row or not all(row.get(k) for k in REQUIRED):
        raise ValueError("wrong width or missing value")
    day = date.fromisoformat(row["dteday"]).isoformat()
    hour, casual, registered, count, work = (
        int(row[k]) for k in ("hr", "casual", "registered", "cnt", "workingday")
    )
    if not 0 <= hour <= 23 or work not in (0, 1):
        raise ValueError("invalid hour or workingday")
    if min(casual, registered) < 0 or count != casual + registered or count > 10**9:
        raise ValueError("invalid rider totals")
    return f"{day}T{hour:02d}:00", (casual, registered, count, work)


def ingest(db, payload, revision=1):
    if revision < 1:
        raise ValueError("expected positive revision")
    rows = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")), strict=True)
    names = rows.fieldnames or []
    if not REQUIRED.issubset(names) or len(names) != len(set(names)):
        raise ValueError("missing or duplicate input column")
    with db:
        # Serialize writers before checking previous versions.
        db.execute("BEGIN IMMEDIATE")
        digest = hashlib.sha256(payload).hexdigest()
        batch = db.execute("INSERT INTO batches(source_digest) VALUES(?)", (digest,)).lastrowid
        for line, row in enumerate(rows, 2):
            try:
                slot, fields = parse(row)
                old = db.execute("""
                    SELECT revision, casual, registered, cnt, workingday
                    FROM observations WHERE slot=? ORDER BY revision DESC LIMIT 1
                """, (slot,)).fetchone()
                if old and revision < old[0]:
                    raise ValueError("stale revision")
                if old and revision == old[0]:
                    if old[1:] != fields:
                        raise ValueError("conflicting payload at same revision")
                    status = "replayed"
                else:
                    status = "corrected" if old else "inserted"
                    db.execute("INSERT INTO observations VALUES(?,?,?,?,?,?,?)",
                               (slot, revision, batch, *fields))
                db.execute("INSERT INTO audit VALUES(?,?,?,?,?,NULL,NULL)",
                           (batch, line, status, slot, revision))
            except ValueError as exc:
                db.execute("INSERT INTO audit VALUES(?,?,'rejected',NULL,NULL,?,?)",
                           (batch, line, str(exc), json.dumps(row)))
    return batch


def reconcile(db, expected):
    actual = dict(db.execute("SELECT day, rides FROM daily"))
    days = sorted(actual.keys() | expected.keys())
    return [{"day": day, "observed": actual.get(day), "expected": expected.get(day)}
            for day in days if actual.get(day) != expected.get(day)]


def export(db, out):
    with out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["slot", "cnt", "workingday", "revision", "batch"])
        writer.writerows(db.execute(
            "SELECT slot,cnt,workingday,revision,batch FROM current_hour ORDER BY slot"
        ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="UCI zip archive or one CSV batch")
    parser.add_argument("--db", default="bikeflow.db")
    parser.add_argument("--revision", type=int, default=1)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    expected = None
    if args.source.suffix.lower() == ".zip":
        with ZipFile(args.source) as z:
            payload = z.read("hour.csv")
            days = csv.DictReader(io.StringIO(z.read("day.csv").decode("utf-8-sig")))
            expected = {}
            for row in days:
                if row["dteday"] in expected:
                    raise ValueError("duplicate control date")
                expected[row["dteday"]] = int(row["cnt"])
    else:
        payload = args.source.read_bytes()
    db = connect(args.db)
    try:
        batch = ingest(db, payload, args.revision)
        counts = dict(db.execute("SELECT status,rows FROM batch_summary WHERE batch=?", (batch,)))
        totals = db.execute("SELECT count(*),sum(rides),sum(missing_hours) FROM daily").fetchone()
        bad = reconcile(db, expected) if expected is not None else []
        print(json.dumps(dict(batch=batch, counts=counts, days=totals[0], rides=totals[1],
                              missing_slots_in_observed_days=totals[2],
                              control_mismatches=len(bad) if expected is not None else None,
                              sample_mismatches=bad[:3]), indent=2))
        if bad or counts.get("rejected") or not counts:
            raise SystemExit(2)
        if args.export:
            export(db, args.export)
    finally:
        db.close()


if __name__ == "__main__":
    main()

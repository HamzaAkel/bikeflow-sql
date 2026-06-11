import csv
import sqlite3
import unittest

from pipeline import connect, ingest, reconcile

HEADER = b"dteday,hr,casual,registered,cnt,workingday\n"
ROW = b"2012-02-29,8,2,3,5,1\n"
FIX = b"2012-02-29,8,3,3,6,1\n"


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)

    def one(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def test_exact_replay(self):
        for _ in range(2):
            ingest(self.db, HEADER + ROW)
        self.assertEqual(self.one("SELECT count(*) FROM observations"), 1)
        self.assertEqual(self.one("SELECT status FROM audit WHERE batch=2"), "replayed")

    def test_conflict_requires_explicit_revision(self):
        ingest(self.db, HEADER + ROW + FIX)
        self.assertEqual(self.one("SELECT rides FROM daily"), 5)
        self.assertEqual(self.one("SELECT status FROM audit WHERE line=3"), "rejected")

    def test_history_and_late_delivery(self):
        ingest(self.db, HEADER + ROW)
        ingest(self.db, HEADER + FIX, 2)
        ingest(self.db, HEADER + ROW)
        self.assertEqual(self.one("SELECT rides FROM daily"), 6)
        self.assertEqual(self.one("SELECT cnt FROM observations WHERE revision=1"), 5)
        self.assertEqual(self.one("SELECT batch FROM current_hour"), 2)
        self.assertEqual(self.one("SELECT reason FROM audit WHERE batch=3"), "stale revision")

    def test_invalid_rows_go_to_quarantine(self):
        for case in (b"2012-02-30,0,1,1,2,1", b"2011-01-02,25,2,3,5,1",
                     b"2011-01-02,2,2,3,4,0", b"2011-01-02,2,-1,3,2,0", b"missing"):
            ingest(self.db, HEADER + case)
        self.assertEqual(self.one("SELECT count(raw) FROM audit WHERE status='rejected'"), 5)
        self.assertEqual(self.one("SELECT count(*) FROM current_hour"), 0)

    def test_parser_error_rolls_back_whole_batch(self):
        with self.assertRaises(csv.Error):
            ingest(self.db, HEADER + ROW + b'"unterminated')
        self.assertEqual(self.one("SELECT count(*) FROM batches"), 0)
        self.assertEqual(self.one("SELECT count(*) FROM observations"), 0)

    def test_missing_is_not_zero(self):
        ingest(self.db, HEADER + ROW)
        self.assertEqual(self.one("SELECT missing_hours FROM daily"), 23)
        self.assertEqual(len(reconcile(self.db, {"2012-02-28": 0})), 2)
        self.assertFalse(reconcile(self.db, {"2012-02-29": 5}))

    def test_malformed_header(self):
        with self.assertRaises(ValueError):
            ingest(self.db, b"cnt,cnt\n5,5\n")

    def test_referential_integrity(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO observations VALUES('x',1,999,1,1,2,1)")

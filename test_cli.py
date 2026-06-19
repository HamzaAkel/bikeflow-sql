"""Exercise the actual CLI transaction and publication boundaries."""
import csv
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


class PublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / "sample.zip"
        self.export = self.root / "hourly.csv"

    def run_batch(self, expected, code):
        with ZipFile(self.archive, "w") as z:
            z.writestr("hour.csv", "dteday,hr,casual,registered,cnt,workingday\n"
                      "2012-01-03,8,2,4,6,1\n2012-01-03,9,0,4,4,1\n")
            z.writestr("day.csv", f"dteday,cnt\n2012-01-03,{expected}\n")
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("pipeline.py").resolve()),
             str(self.archive), "--export", str(self.export)],
            cwd=self.root, capture_output=True, text=True, timeout=15
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout)

    def test_control_failure_holds_export_then_clean_replay_publishes(self):
        rejected = self.run_batch(11, 2)
        self.assertFalse(self.export.exists())
        self.assertEqual(rejected["sample_mismatches"][0]["observed"], 10)
        replay = self.run_batch(10, 0)
        self.assertEqual(replay["counts"], {"replayed": 2})
        with self.export.open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["cnt"] for r in rows], ["6", "4"])
        self.assertEqual({r["batch"] for r in rows}, {"1"})

    def test_sql_investigation_reads_the_same_database(self):
        self.run_batch(10, 0)
        db = sqlite3.connect(self.root / "bikeflow.db")
        self.addCleanup(db.close)
        reports = Path(__file__).with_name("trace.sql").read_text(encoding="utf-8")
        results = [db.execute(q).fetchall() for q in reports.split(";") if q.strip()]
        self.assertEqual(len(results[2]), 22)
        self.assertEqual(results[3], [])

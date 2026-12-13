import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import metrics


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(metrics, "DB", Path(self.tmp.name) / "metrics.sqlite3")
        p.start()
        self.addCleanup(p.stop)
        self.now = 1800000000
        p = patch.object(metrics.time, "time", return_value=self.now)
        p.start()
        self.addCleanup(p.stop)

    def test_empty(self):
        self.assertEqual(metrics.history(24)["t"], [])

    def test_weighted_average(self):
        metrics.record(self.now - 120, (10,) * 6)
        metrics.record(self.now - 119, (20,) * 6)
        metrics.record(self.now - 60, (60,) * 6)
        h = metrics.history(24)
        self.assertEqual(len(h["t"]), 1)
        for k in metrics.KEYS:
            self.assertEqual(h[k], [30.0])

    def test_retention(self):
        metrics.record(self.now - metrics.RETENTION - 60, (1,) * 6)
        metrics.record(self.now, (2,) * 6)
        from contextlib import closing
        with closing(metrics.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM metrics").fetchone()[0], 1)

    def test_periods(self):
        metrics.record(self.now, (42,) * 6)
        for hours in (1, 24, 168, 720):
            self.assertEqual(metrics.history(hours)["cpu"], [42.0])
        with self.assertRaises(ValueError):
            metrics.history(2)

    def test_persistence(self):
        metrics.record(self.now, (7,) * 6)
        self.assertEqual(metrics.history(1)["ram"], [7.0])

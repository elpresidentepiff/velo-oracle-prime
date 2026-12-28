import unittest

from metrics import parse_export, summarize

HEADER = "date,race_id,model,won,in_frame\n"


class MetricsTests(unittest.TestCase):
    def test_unknown_outcomes_do_not_count_as_losses(self):
        rows = parse_export(HEADER + "2026-01-01,r1,A,1,1\n2026-01-01,r2,A,,\n")
        group = summarize(rows)[0]
        self.assertEqual((group["races"], group["settled"], group["win_pct"]), (2, 1, 100))

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            parse_export(HEADER + "2026-01-01,r1,A,1,1\n2026-01-01,r1,A,0,0\n")

    def test_inconsistent_result_rejected(self):
        with self.assertRaises(ValueError):
            parse_export(HEADER + "2026-01-01,r1,A,1,0\n")

from datetime import date
from unittest import TestCase

from gold.domain import paise, breakdown, following, schedule


class Arithmetic(TestCase):
    def test_hand_computed_tie(self):
        # 10 rupees net / 8,000 = 0.00125 g exactly. Half-even gives 0.0012.
        self.assertEqual(breakdown(1030, 800000), {
            "total": "10.30", "gold_value": "10.00", "gst": "0.30",
            "rate": "8000.00", "grams": "0.0013"})

    def test_fraction_and_boundaries(self):
        self.assertEqual(breakdown(33333, 800000), {
            "total": "333.33", "gold_value": "323.62", "gst": "9.71",
            "rate": "8000.00", "grams": "0.0405"})
        self.assertEqual(breakdown(50000, 800000)["grams"], "0.0607")
        self.assertEqual(paise("1,00,000.00"), 10000000)
        self.assertEqual(paise("10"), 1000)
        for raw in ("-5000", "0.50", "1,00", "5e2", "NaN", "10.001", "100000.01", 20.0):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                paise(raw)

    def test_month_end_keeps_original_anchor(self):
        for year, feb in ((2027, 28), (2028, 29)):
            s = schedule(date(year, 1, 1), "monthly", "31")
            d = following(s.first, s.every, s.anchor)
            self.assertEqual(d, date(year, 2, feb))
            self.assertEqual(following(d, s.every, s.anchor), date(year, 3, 31))
        self.assertEqual(following(date(2026, 12, 31), "monthly", 31), date(2027, 1, 31))

    def test_reject_past_and_impossible_dates(self):
        for start in ("yesterday", "2027-02-29", "2026-05-01", "32"):
            with self.assertRaises(ValueError):
                schedule(date(2027, 1, 2), "monthly", start)

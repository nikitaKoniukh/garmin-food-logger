from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from foodlogger.parse import confirmation_line, parse_with_rules
from foodlogger.schema import FOOD_FIELDS, is_complete_format


WHEN = datetime(2026, 12, 22, 8, 15, tzinfo=timezone.utc)


class ParseTests(unittest.TestCase):
    def test_breakfast_eggs_and_banana(self) -> None:
        entries = parse_with_rules("На завтрак я съел два яйца и банан.", WHEN)
        self.assertEqual(len(entries), 2)
        for entry in entries:
            self.assertTrue(is_complete_format(entry))
            self.assertEqual(set(entry), set(FOOD_FIELDS))
            self.assertEqual(entry["date"], "2026-12-22")
            self.assertEqual(entry["meal"], "Завтрак")
            self.assertEqual(entry["source"], "garmin-voice")
            self.assertIsNotNone(entry["kcal"])
        products = [e["product"] for e in entries]
        self.assertTrue(any("яйц" in p for p in products))
        self.assertTrue(any("банан" in p for p in products))
        eggs = next(e for e in entries if "яйц" in e["product"])
        self.assertEqual(eggs["portion"], "2 шт")
        self.assertEqual(eggs["kcal"], 140)
        line = confirmation_line(entries, "На завтрак я съел два яйца и банан.")
        self.assertIn("банан", line)

    def test_unknown_food_is_flagged(self) -> None:
        entries = parse_with_rules("съел загадочный домашний пирог", WHEN)
        self.assertEqual(len(entries), 1)
        self.assertTrue(is_complete_format(entries[0]))
        self.assertIn("needsEstimate", entries[0]["note"])
        self.assertIsNone(entries[0]["kcal"])
        self.assertIn("пирог", entries[0]["product"])

    def test_hebrew_name_kept_when_known(self) -> None:
        entries = parse_with_rules("на обед חומוס и пита", WHEN)
        self.assertGreaterEqual(len(entries), 2)
        products = " ".join(e["product"] for e in entries)
        self.assertTrue("חומוס" in products or "хумус" in products)
        self.assertEqual(entries[0]["meal"], "Обед")


if __name__ == "__main__":
    unittest.main()

"""Покрытие рынка (решение пользователя 26.11): без 100 % проверенных ниш новую нишу не называем. Синтетика, без сети."""
import unittest
from unittest import mock

from src import coverage


MASTER = [{"id": 1, "subject": "Кисти", "root": "Красота"}, {"id": 2, "subject": "Ножи", "root": "Дом"},
          {"id": 3, "subject": "Термосы", "root": "Дом"}, {"id": 4, "subject": "Футболки", "root": "Одежда"},
          {"id": 5, "subject": "Держатели на магните", "root": "Авто"}]


class Coverage(unittest.TestCase):
    def run_status(self, have_products, have_trends):
        with mock.patch.object(coverage, "has_products", side_effect=lambda sid, m: 500 if sid in have_products else None), \
             mock.patch.object(coverage, "has_trends", side_effect=lambda sid, m=None: sid in have_trends):
            return coverage.status(MASTER, "2026-10")

    def test_exclusions_not_in_universe(self):                      # одежда и магниты — вне M
        self.assertEqual([m["id"] for m in coverage.universe(MASTER)], [1, 2, 3])

    def test_partial_coverage_blocks_new_niche(self):
        st = self.run_status({1, 2}, {1, 2})
        self.assertEqual((st["N"], st["M"]), (2, 3))
        ok, text = coverage.gate(st)
        self.assertFalse(ok)
        self.assertIn("проверено 2 из 3", text)
        self.assertEqual(st["requests_left"], 2)                      # ниша 3: карточки + ряд

    def test_products_without_trends_is_not_checked(self):
        st = self.run_status({1, 2, 3}, {1})
        self.assertEqual(st["N"], 1)

    def test_full_coverage_opens_gate(self):
        ok, text = coverage.gate(self.run_status({1, 2, 3}, {1, 2, 3}))
        self.assertTrue(ok)
        self.assertIn("проверено 3 из 3", text)

    def test_decision_reports_coverage_only_in_discovery(self):
        from src import decision
        with mock.patch("src.coverage.gate", return_value=(False, "⛔ проверено 2 из 3")):
            self.assertIn("2 из 3", decision.coverage_note({"mode": "DISCOVERY"}))
            self.assertEqual(decision.coverage_note({"mode": "FROZEN_TEST"}), "")


class WinterFactorFollowsDataMonth(unittest.TestCase):
    def test_winter_relative_to_data_month_not_july(self):          # аудит 26.11: было «к июлю» при любом data_month
        from src import screen_white as sw
        series = {"2025-12": {"sales": 300}, "2026-01": {"sales": 240}, "2026-02": {"sales": 210},
                  "2026-07": {"sales": 100}, "2026-10": {"sales": 250}}
        with mock.patch("src.score.monthly", return_value=series):
            self.assertEqual(sw.winter_factor(1, "2026-07"), 2.5)       # 250 / 100
            self.assertEqual(sw.winter_factor(1, "2026-10"), 1.0)       # 250 / 250 — тот же ряд, другой месяц данных
        self.assertEqual(sw.last_winter("2026-10"), ["2025-12", "2026-01", "2026-02"])


@unittest.skipUnless(__import__("glob").glob("data/processed/niche_pool_2*.json") and __import__("glob").glob("data/processed/niche_master_2*.json"),
                     "нет локальных данных (CI)")
class EveryNicheHasAnAnswer(unittest.TestCase):
    def test_pool_covers_whole_universe(self):                      # [пользователь 26.11] у каждой ниши M — ответ
        import glob
        import json
        pool = json.load(open(sorted(glob.glob("data/processed/niche_pool_2*.json"))[-1], encoding="utf-8"))
        ids = {p["id"] for p in pool}
        self.assertTrue({m["id"] for m in coverage.universe()} <= ids)
        self.assertTrue(all(p.get("status") for p in pool))
        self.assertTrue(all(p.get("why") for p in pool if p["status"] in ("ОТСЕЯНО", "НЕТ СЕГМЕНТА", "НЕТ ДАННЫХ")))


if __name__ == "__main__":
    unittest.main()

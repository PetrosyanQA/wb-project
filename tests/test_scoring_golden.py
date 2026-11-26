"""Эталоны оценки сегментов (аудит 26.11): известные ловушки дают известный ответ. Синтетика — без данных; реальные — пропуск в CI."""
import datetime as dt
import glob
import json
import unittest
from unittest import mock

from src import data_quality as dq
from src import score


def seg(**kw):
    base = dict(id=999999, subj="тест", band="1000-1500", cards=60, new=15, new_q=40, new_p25=40, new_p50=60, sales=5000,
                top1=15, top6=40, sellers=40, buyer=1290, spp=18, spp_used=18, buyout=85, vol=0.8, vol_assumed=False,
                margin15=25.0, margin_spp0=10.0, drr=15, month_est=100000, month_est_winter=90000, winter=0.9, yuan_unreliable=False)
    base.update(kw)
    return base


GROW = {"sales_yoy": 0.3, "sellers_yoy": 0.05, "per_seller_yoy": 0.24, "period": "тест"}
FRESH = dt.date(2026, 8, 15)          # данные «свежие» относительно data_month 2026-07


class ScoringRules(unittest.TestCase):
    def setUp(self):
        score.growth.cache_clear()
        score.master.cache_clear()
        self.g = mock.patch.object(score, "growth", return_value=GROW)
        self.m = mock.patch.object(score, "master", return_value={})
        self.d = mock.patch.object(dq, "data_age_days", return_value=(FRESH - dt.date(2026, 7, 31)).days)
        for p in (self.g, self.m, self.d):
            p.start()

    def tearDown(self):
        mock.patch.stopall()

    def test_clean_segment_is_candidate_grade_a(self):
        a = score.assess(seg())
        self.assertEqual((a["status"], a["grade"]), ("КАНДИДАТ", "A"))
        self.assertIn("РАСТУЩАЯ", [k for k, _ in a["labels"]])

    def test_one_newcomer_is_low_data(self):                       # 518 гарнитуры: 5 карточек, 1 новичок
        a = score.assess(seg(cards=5, new=1))
        self.assertEqual((a["status"], a["grade"], a["score"]), ("МАЛО ДАННЫХ", "D", 0))

    def test_monopoly_on_small_sample_is_caught(self):              # раньше не проверялась при < 40 карточках
        a = score.assess(seg(cards=25, top1=30, top6=90))
        self.assertEqual(a["status"], "МОНОПОЛИЯ")

    def test_electronics_guess_yuan_cannot_be_candidate(self):     # геймпады / принтеры: ¥ = 11 % врёт
        a = score.assess(seg(yuan_unreliable=True))
        self.assertEqual(a["status"], "ПРОВЕРИТЬ ¥")
        self.assertNotEqual(a["grade"], "A")

    def test_weak_newcomers(self):
        self.assertEqual(score.assess(seg(new_q=5))["status"], "СЛАБЫЙ СПРОС")

    def test_unprofitable_at_spp0(self):
        a = score.assess(seg(margin_spp0=-3.0))
        self.assertEqual(a["status"], "НЕ ПРИБЫЛЬНО")

    def test_saturation_is_late(self):                              # продавцов +60 %, продажи на продавца −30 %
        with mock.patch.object(score, "growth", return_value={"sales_yoy": 0.1, "sellers_yoy": 0.6, "per_seller_yoy": -0.31, "period": "т"}):
            self.assertEqual(score.assess(seg())["status"], "ПОЗДНО")

    def test_unknown_season_not_candidate_growth_is_info_only(self):
        self.assertEqual(score.assess(seg(winter=None, month_est_winter=None))["status"], "ПРОВЕРИТЬ")
        with mock.patch.object(score, "growth", return_value=None):      # backtest 26.11: рост не предсказывает → не блокирует
            a = score.assess(seg())
        self.assertEqual((a["status"], a["grade"]), ("КАНДИДАТ", "A"))
        self.assertEqual(a["score"], score.assess(seg())["score"])       # и не меняет оценку

    def test_size_does_not_win_over_confidence(self):              # большой, но недостоверный сегмент ниже маленького достоверного
        big = score.assess(seg(month_est=400000, month_est_winter=400000, cards=8, new=2))
        small = score.assess(seg())
        self.assertGreater(small["score"], big["score"])

    def test_old_data_caps_grade(self):
        with mock.patch.object(dq, "data_age_days", return_value=118):
            self.assertEqual(score.assess(seg())["grade"], "B")


class ScreenHelpers(unittest.TestCase):
    def test_quantile_p25(self):
        from src.screen_white import quantile
        self.assertEqual(quantile([1, 2, 3, 4, 5, 6, 7, 8], 0.25), 3)
        self.assertEqual(quantile([], 0.25), 0)

    def test_unreliable_yuan_words(self):
        from src.screen_white import yuan_unreliable
        self.assertTrue(yuan_unreliable("Геймпады", None))
        self.assertTrue(yuan_unreliable("Микрофоны", ""))
        self.assertFalse(yuan_unreliable("Кисти косметические", "отказное"))


class VerifierCatchesInventedNumbers(unittest.TestCase):
    def test_numbers_must_come_from_dossier(self):
        from src.verify import check
        d = {"sid": 437, "month_est": 103093, "segment": {"top6": 54, "buyer": 1390}, "growth": {"sales_yoy": 0.12}}
        ok = "Прибыль 103 093 ₽/мес, цена 1390 ₽, топ-6 54 %, рост +12 % год к году."
        self.assertEqual(check(ok, d, {437.0}), [])
        bad = check("Прибыль 250 000 ₽/мес, топ-6 54 %.", d, {437.0})
        self.assertEqual([x for x, _ in bad], [250000.0])
        self.assertEqual(check("Выкуп 71 % — НЕ ПРОВЕРЕНО (нет КП).", d, set()), [])     # честно помеченное не ловим
        self.assertEqual(check("Полосы 1 500–2 000 ₽ в 2026 году, Saleflow 401.", d, set()), [])  # границы, годы, коды

    def test_verifier_is_not_toothless(self):                        # 26.11: допуск 1 % + все файлы подтверждали 73–100 % выдумок
        import random
        from src.verify import confirmed
        known = [float(x) for x in range(0, 300000, 997)]           # ~300 чисел, как в досье с сегментами
        rnd = random.Random(3)
        xs = [rnd.randint(1000, 1000000) for _ in range(500)]
        self.assertLess(sum(confirmed(x, known) for x in xs) / len(xs), 0.05)


class DecisionCompetitionGate(unittest.TestCase):
    def test_monopoly_rejects_and_missing_gate_does_not_block(self):
        from src.decision import decide
        g = {k: {"status": "PASS"} for k in ("external_demand", "wb_demand", "legal", "sample", "skeptic", "test_sales")}
        g.update(uniqueness={"status": "SUPPORTED"}, supplier={"status": "VERIFIED"}, economics={"status": "VERIFIED"})
        c = {"gates": g, "trial_batch_cost_rub": 10000}
        self.assertEqual(decide(c)["decision"], "SCALE")                          # ворот competition нет → не блокирует
        c["gates"]["competition"] = {"status": "FAIL"}
        self.assertEqual(decide(c)["decision"], "REJECT")


HAS_DATA = bool(glob.glob("data/processed/screen_white_*_all.json") and glob.glob("data/processed/niche_master_*.json"))


@unittest.skipUnless(HAS_DATA, "нет локальных данных (CI)")
class RealSegments(unittest.TestCase):
    """Кандидаты старой копилки 25.11, которые были артефактом выборки, больше не КАНДИДАТ."""

    @classmethod
    def setUpClass(cls):
        f = sorted(glob.glob("data/processed/screen_white_*_all.json"))[-1]
        cls.segs = json.load(open(f, encoding="utf-8"))

    def statuses(self, sid):
        from src.niche_pool import tags
        return {score.assess(s, tags(s))["status"] for s in self.segs if s["id"] == sid}

    def test_headsets_518_not_candidate(self):
        self.assertNotIn("КАНДИДАТ", self.statuses(518))

    def test_gamepads_524_not_candidate(self):
        self.assertNotIn("КАНДИДАТ", self.statuses(524))

    def test_microphones_1142_needs_real_yuan(self):
        st = self.statuses(1142)
        self.assertNotIn("КАНДИДАТ", st)


if __name__ == "__main__":
    unittest.main()

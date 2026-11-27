"""Эталонные проверки досье (внешнее исследование 03.11: «evals») — известные случаи дают известный ответ.
Работают на локальных данных; в CI без данных пропускаются."""
import glob
import unittest
from unittest import mock

from src import dossier

HAS_DATA = bool(glob.glob("data/processed/niche_master_*.json") and glob.glob("data/raw/evirma/*/ranges.json")
                and glob.glob("data/processed/screen_white_*_all.json"))


def run(sid, queries, yuan, price=None, vol=None):
    with mock.patch.object(dossier, "saleflow_blocks", return_value=({}, [], "eval: Saleflow не вызывается")), \
         mock.patch.object(dossier, "card_facts", return_value={}):
        return dossier.build(sid, queries, yuan, price, vol=vol, save=False)


@unittest.skipUnless(HAS_DATA, "нет локальных данных (CI)")
class DossierGoldenTest(unittest.TestCase):
    def test_printers_rejected_on_real_yuan(self):          # 02.11: 1688 ¥249 при потолке ¥123
        r = run(3625, ["принтер для тату"], 249)
        self.assertEqual(r["decision"], "REJECT")

    def test_gamepads_rejected_on_real_yuan(self):          # 02.11: 1688 ¥48 при потолке ¥22
        r = run(524, ["геймпад"], 48)
        self.assertEqual(r["decision"], "REJECT")

    def test_brushes_not_above_watchlist(self):              # нет образца и КП → максимум WATCHLIST
        r = run(437, ["набор кистей с подписями"], 18, 2690, 1.0)
        self.assertIn(r["decision"], ("HOLD", "WATCHLIST"))
        self.assertTrue(r["blueprint"], "чертёж из жалоб пуст")

    def test_magnet_is_legal_fail(self):                     # запрет пользователя
        r = run(1142, ["микрофон на магните"], 30)
        self.assertEqual(r["legal"], "FAIL")
        self.assertEqual(r["decision"], "REJECT")


if __name__ == "__main__":
    unittest.main()

"""Excel-отчёт (решение пользователя 27.11): точность — «—» вместо 0, источники, независимая проверка, копия в Google Drive."""
import glob
import tempfile
import unittest
from pathlib import Path

from src import excel_report as X

CFG = {"top1_max": 35, "top6_max": 65, "monopoly_min_cards": 5, "min_cards": 20, "min_newcomers": 5}
MONTHS = [f"2025-{m:02d}" for m in range(7, 13)] + [f"2026-{m:02d}" for m in range(1, 8)]          # 13 месяцев до 2026-07


def fake_sources(gate_ok=False, age=118):
    master = [{"id": 1, "subject": "Кисти", "root": "Красота", "status": "ХОРОШАЯ", "rev_mln": 120.5, "sales": 50000, "sellers": 300,
               "per_seller": 160, "buyout": 82, "lost_pct": 12.0, "turnover": 14, "new_items_pct": 6.0, "todo": "сегменты в копилке"},
              {"id": 2, "subject": "Ножи", "root": "Дом", "status": "ПОГРАНИЧНАЯ", "rev_mln": 40.0, "sales": 20000, "sellers": 90},
              {"id": 3, "subject": "Термосы", "root": "Дом", "status": "ХОРОШАЯ"}]
    pool = {1: {"id": 1, "status": "КАНДИДАТ", "grade": "A", "score": 90000, "month_est": 95000, "band": "1000-1500", "buyer": 1290, "cards": 60,
                "new": 15, "new_q": 40, "new_p50": 60, "top1": 15, "top6": 40, "sellers": 40, "margin15": 25.0, "margin_spp0": 10.0,
                "com": 26, "spp": 18, "vol": 0.8, "buyout": 85, "labels": ["СЛАБАЯ КОНКУРЕНЦИЯ: топ-1 15 %"], "traps": [], "grade_why": []},
            2: {"id": 2, "status": "ОТСЕЯНО", "grade": "—", "score": 0, "month_est": 30000, "band": "2000-2600", "cards": 25, "new": 6, "new_q": 22,
                "why": ["оценка 30 000 ₽/мес < 50 000"], "traps": []},
            3: {"id": 3, "status": "НЕТ ДАННЫХ", "grade": "—", "score": 0, "why": ["нет карточек"], "traps": []}}
    segs = {2: [{"id": 2, "subj": "Ножи", "band": "2000-2600", "cards": 25, "sales": 900, "new": 6, "new_q": 22, "new_p50": 30, "top1": 20, "top6": 50,
                 "sellers": 14, "buyer": 2200, "seller": 2680, "com": 24, "spp": 18, "buyout": 80, "vol": 0.9, "vol_assumed": False, "margin15": 20.0,
                 "margin_spp0": 8.0, "yest": 18.0, "yuan_unreliable": False, "month_est": 30000, "month_est_winter": None, "winter": None}]}
    series = {m: {"sales": 1000 + 100 * i, "sellers": 50, "n": 1} for i, m in enumerate(MONTHS)}
    series["2026-01"]["sales"] = 5000                                                          # пик
    req = {1: {"id": 1, "subject": "Кисти", "docs": "отказное письмо", "chz": "нет", "flags": "", "verdict": "🟢 без документов", "why": ""},
           2: {"id": 2, "subject": "Ножи", "docs": "декларация", "chz": "нет", "flags": "", "verdict": "🟡 документы", "why": ""}}
    rows1 = [{"sales": 100 - 10 * i, "seller": f"S{i}", "id": i} for i in range(10)]            # 10 карточек, разные продавцы
    cov = {"N": 3 if gate_ok else 1, "M": 3, "pct": 100.0 if gate_ok else 33.3, "month": "2026-07"}
    return X.Sources(
        month="2026-07", universe=master, master={m["id"]: m for m in master}, pool=pool, segs=segs, req=req, season={},
        monthly=lambda sid: series if sid == 1 else {}, growth=lambda sid: None,
        products=lambda sid: (rows1, {"limit": 500}) if sid == 1 else (None, {}), winter=lambda sid: 1.46 if sid == 1 else None,
        assess=lambda seg: ("ОТСЕЯНО", "—"), coverage=cov,
        gate=(gate_ok, "проверено 3 из 3" if gate_ok else "⛔ проверено 1 из 3"), decision={"decision": "HOLD", "product": "Кисти"},
        dossiers=[], skeptic={}, cfg=CFG, age_days=age)


class ExcelBuild(unittest.TestCase):
    def setUp(self):
        self.s = fake_sources()
        self.wb = X.build_workbook(self.s)
        self.ws = self.wb[X.S1]
        hdr = [self.ws.cell(X.HEADER_ROW, j).value for j in range(1, self.ws.max_column + 1)]
        self.row = lambda sid: {h: self.ws.cell(i, j).value for i in range(5, self.ws.max_row + 1) if self.ws.cell(i, 1).value == sid
                                for j, h in enumerate(hdr, 1)}

    def test_all_sheets_and_one_row_per_niche(self):
        self.assertEqual(self.wb.sheetnames, [X.S0, X.S1, X.S2, X.S3, X.S4, X.S5, X.S6, X.S7])
        self.assertEqual(self.ws.max_row - X.HEADER_ROW, 3)                                   # 3 ниши = 3 строки

    def test_missing_is_dash_never_zero(self):                                                # главное правило точности
        r3 = self.row(3)
        for h in ("Գնահատական", "Գագաթնակետի ամիս", "Ամպլիտուդ ×", "Ձմռան գործակից (դեկ–փետր / data_month)", "Մենաշնորհ (top-500, նիշա)", "Փաստաթղթեր"):
            self.assertEqual(r3[h], X.DASH, h)
        self.assertEqual(self.row(2)["Գնահատական"], X.DASH)                                    # ОТСЕЯНО: оценки нет, а не 0
        self.assertIn("ամսական շարք չկա", r3["Բացակա տվյալներ"])

    def test_status_and_season_values(self):
        r1 = self.row(1)
        self.assertEqual((r1["Կարգավիճակ"], r1["Վստահելիություն A–D"], r1["Գնահատական"]), ("КАНДИДАТ", "A", 90000))
        self.assertEqual((r1["Գագաթնակետի ամիս"], r1["Սեզոնի աղբյուր"]), ("2026-01", "Saleflow trends"))
        self.assertEqual(r1["Ամպլիտուդ ×"], round(5000 / 1000, 2))
        self.assertEqual(r1["Փաստաթղթեր"], "отказное письмо")
        self.assertEqual(r1["Թույլատրվածություն"], "ԹՈՒՅԼԱՏՐՎԱԾ")
        self.assertEqual(self.row(2)["Թույլատրվածություն"], "ԹՈՒՅԼԱՏՐՎԱԾ, ձևակերպել")

    def test_fallback_to_segment_when_pool_has_no_field(self):                                # ОТСЕЯНО: комиссия и СПП из screen_white
        r2 = self.row(2)
        self.assertEqual((r2["Կոմիսիա % (FBS, կաբինետ AM)"], r2["Buyout %"]), (24, 80))

    def test_preliminary_banner_follows_coverage_and_age(self):
        self.assertIn("ՆԱԽՆԱԿԱՆ", self.ws["A2"].value)
        ok = X.build_workbook(fake_sources(gate_ok=True, age=10))[X.S1]
        self.assertIsNone(ok["A2"].value)                                                       # 100 % и свежие данные — без пометки
        old = X.build_workbook(fake_sources(gate_ok=True, age=118))[X.S1]
        self.assertIn("118", old["A2"].value)

    def test_sources_sheet_describes_every_column_of_every_sheet(self):
        ws7 = self.wb[X.S7]
        described = {(ws7.cell(i, 1).value, ws7.cell(i, 2).value) for i in range(5, ws7.max_row + 1)}
        for sheet, cols in ((X.S1, X.cols_main(self.s)), (X.S2, X.cols_season(self.s)), (X.S4, X.cols_mono(self.s)), (X.S5, X.cols_docs(self.s))):
            for c in cols:
                self.assertIn((sheet, c.header), described)

    def test_no_seller_names_in_workbook(self):
        for ws in self.wb:
            for row in ws.iter_rows(values_only=True):
                self.assertFalse(any(isinstance(v, str) and v.startswith("S") and v[1:].isdigit() for v in row))


class Pieces(unittest.TestCase):
    def test_monopoly_stats(self):
        rows = [{"sales": 70, "seller": "A", "id": 1}] + [{"sales": 5, "seller": f"B{i}", "id": 10 + i} for i in range(6)]
        r = X.monopoly_stats(rows, CFG)
        self.assertEqual((r["top1"], r["label"]), (70.0, "ՄԵՆԱՇՆՈՐՀ"))
        self.assertEqual(r["sellers"], 7)
        self.assertEqual(X.monopoly_stats([{"sales": 5, "seller": "A", "id": 1}], CFG)["label"], "ՏՎՅԱԼՆԵՐԸ ՔԻՉ ԵՆ")
        self.assertIsNone(X.monopoly_stats([], CFG))

    def test_copy_to_drive(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.xlsx"
            f.write_bytes(b"x")
            (Path(d) / "My Drive").mkdir()                                                          # его создаёт Google Drive for Desktop
            dst, note = X.copy_to_drive(f, str(Path(d) / "My Drive" / "wb"), "wb.xlsx")           # родитель есть, wb создаётся
            self.assertTrue(dst and Path(dst).read_bytes() == b"x")
            dst2, note2 = X.copy_to_drive(f, str(Path(d) / "нет" / "такой" / "wb"), "wb.xlsx")   # нет Google Drive — не ошибка
            self.assertIsNone(dst2)
            self.assertIn("Google Drive", note2)
            self.assertIsNone(X.copy_to_drive(f, None, "wb.xlsx")[0])

    def test_query_filters_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "q.xlsx"
            X.build_workbook(fake_sources()).save(p)
            self.assertEqual([r["id"] for r in X.query("Կարգավիճակ=КАНДИДАТ", str(p))], [1])
            self.assertEqual([r["id"] for r in X.query("ЧЗ=нет;Գնահատական>=50000", str(p))], [1])
            self.assertEqual(len(X.query("Կարգավիճակ!=КАНДИДАТ", str(p))), 2)


HAS_REAL = bool(glob.glob("reports/WB_*.xlsx") and glob.glob("data/processed/niche_pool_2*.json") and glob.glob("data/processed/niche_master_2*.json"))


@unittest.skipUnless(HAS_REAL, "нет локального файла и данных (CI)")
class CheckCatchesErrors(unittest.TestCase):
    def test_check_flags_corrupted_cells_and_passes_clean_file(self):
        from openpyxl import load_workbook
        src = sorted(glob.glob("reports/WB_*.xlsx"))[-1]
        s = X.load_sources()
        self.assertEqual(X.check(src, n=0, s=s), [])                                          # чистый файл: расхождений нет
        with tempfile.TemporaryDirectory() as d:
            bad = str(Path(d) / "bad.xlsx")
            wb = load_workbook(src)
            ws = wb[X.S1]
            hdr = {ws.cell(X.HEADER_ROW, j).value: j for j in range(1, ws.max_column + 1)}
            row = next(i for i in range(5, ws.max_row + 1) if ws.cell(i, 1).value == 437)
            ws.cell(row, hdr["Կարգավիճակ"]).value = "КАНДИДАТ"
            wb.save(bad)
            res = X.check(bad, n=0, s=s)
            self.assertTrue(any("437" in r and "статус" in r for r in res), res)


if __name__ == "__main__":
    unittest.main()

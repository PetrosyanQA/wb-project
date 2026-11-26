"""Копилка хороших ниш (пока ждём Saleflow): лучший сегмент каждой ниши + метки ловушек + что проверить. 0 запросов.

    python -m src.niche_pool                 # из самого свежего data/processed/screen_white_*_all.json
    python -m src.niche_pool --min-month 50000

Вход — `python -m src.screen_white --all` (все ниши, кроме одежды/обуви/магнитов). Выход:
  reports/niche_pool_<дата>.md                 — таблица кандидатов по статусам (полный текст для чтения)
  data/processed/niche_pool_<дата>.json        — то же для кода
  data/processed/niche_collect_queue_<дата>.json — ниши без товаров за июль (докачать, когда вернётся Saleflow)
Статусы и метки — src/score.py assess() (цикл 26.11 после аудита): ЛОВУШКА → МАЛО ДАННЫХ (< 20 карточек / < 5 новичков) →
НЕ ПРИБЫЛЬНО → ПРОВЕРИТЬ ¥ (техника: ¥ = 11 % врёт) → МОНОПОЛИЯ (при любом числе карточек) → ПОЗДНО (насыщение) →
ПРОВЕРИТЬ (сезон / объём неизвестны) → КАНДИДАТ. Сортировка — по оценке (P25 новичка × достоверность × рост), не по размеру ниши.
Цифры — Saleflow data_month (данным > 30 дней — предварительно) и модель am_fbs с ¥ = 11 % цены [допущение] при СПП ≤ 18 и ДРР 15.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import sys
from pathlib import Path

from src.project_cfg import get as P

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
SUMMER = ("палат", "шатр", "беседк", "бассейн", "круги для плав", "сорняк", "защиты растений", "насосы", "ролики", "спальник",
          "туристич", "надувн", "солнцезащ", "вентилятор", "кондиционер", "удобрен", "семена", "газон", "садов", "полив", "купальн")
BULKY = ("наполнител", "аэрогрил", "водонагрев", "гантел", "штанг", "мебел", "матрас", "холодильник", "плиты", "стиральн")
BRAND_ELEC = ("наушник", "смарт-час", "смартфон", "планшет", "ssd", "накопител", "ноутбук", "телевизор", "приставк", "медиаплеер",
              "игровые консоли", "геймпад")      # [аудит R2] брендовые: no-name из Китая не продаётся рядом с Sony/Xbox
BOOKS = ("книг", "учебник", "журнал")
CLOTH_ROOTS = ("одежд", "обувь", "белье")


def tags(r: dict) -> list[str]:
    s, t, flags = str(r["subj"]).lower(), [], str(r.get("flags") or "").lower()
    if any(w in s for w in SUMMER):
        t.append("летний сезон")
    if any(w in s for w in BULKY) or (not r["vol_assumed"] and r["vol"] > 3):
        t.append("громоздкое")
    if any(w in s for w in BRAND_ELEC):
        t.append("брендовая электроника (¥ ≠ 11 %)")
    if any(w in s for w in BOOKS):
        t.append("книги")
    return t


def notes(r: dict) -> list[str]:
    n, flags = [], str(r.get("flags") or "").lower()
    if r["winter"] is None:
        n.append("сезон ?")
    elif r["winter"] < 0.8:
        n.append(f"зимой ×{r['winter']}")
    if r["verdict"] in ("🟡", "❓", "❌"):
        n.append({"🟡": "документы", "❓": "документы ?", "❌": "ЧЗ/документы — оформить"}[r["verdict"]])
    if "электро" in flags or "батарея" in flags:
        n.append("электроника/аккумулятор")
    if "жидкость" in flags:
        n.append("жидкость")
    if r["vol_assumed"]:
        n.append("объём — допущение 2 л")
    if r["top6"] > 60 and r["cards"] >= P("pool.monopoly_min_cards"):
        n.append(f"топ-6 {r['top6']} %")
    return n


STATUSES = ("КАНДИДАТ", "ПРОВЕРИТЬ", "ПРОВЕРИТЬ ¥", "МОНОПОЛИЯ", "ПОЗДНО", "НЕ ПРИБЫЛЬНО", "СЛАБЫЙ СПРОС", "МАЛО ДАННЫХ", "ЛОВУШКА")


def build(src: str, min_month: int) -> tuple[list[dict], list[dict]]:
    from src.score import assess, month, niche_per_card
    seg = json.load(open(src, encoding="utf-8"))
    npc = niche_per_card(seg)
    good = [r for r in seg if r["ymax_pct"] >= P("pool.china_pct") * P("pool.ymax_ratio") - 0.001
            and r["batch_units"] >= P("pool.batch_min_units") and (r["winter"] is None or r["winter"] >= P("pool.winter_min"))
            and month(r) >= min_month]
    best: dict[int, tuple[dict, dict]] = {}          # лучший сегмент ниши — по оценке assess(), а не по ₽/мес
    for r in good:
        a = assess(r, tags(r), npc.get(r["id"]))
        if r["id"] not in best or (STATUSES.index(a["status"]), -a["score"]) < (STATUSES.index(best[r["id"]][1]["status"]), -best[r["id"]][1]["score"]):
            best[r["id"]] = (r, a)
    pool = []
    for r, a in sorted(best.values(), key=lambda x: (STATUSES.index(x[1]["status"]), -x[1]["score"])):
        t = tags(r)
        n = notes(r)
        pool.append({"id": r["id"], "subject": r["subj"], "status": a["status"], "grade": a["grade"], "grade_why": a["grade_why"],
                     "labels": [f"{k}: {v}" for k, v in a["labels"]], "score": a["score"], "growth": a["growth"],
                     "band": r["band"], "buyer": r["buyer"],
                     "cards": r["cards"], "sales": r["sales"], "new": r["new"], "new_p25": r["new_p25"], "new_p50": r["new_p50"],
                     "new_q": r["new_q"], "top1": r["top1"],
                     "top6": r["top6"], "sellers": r["sellers"], "vol": r["vol"], "spp": r["spp"], "spp_used": r["spp_used"], "com": r["com"],
                     "buyout": r["buyout"], "ymax": r["ymax"], "margin15": r["margin15"], "margin_spp0": r["margin_spp0"],
                     "profit": r["profit"], "yuan_unreliable": r["yuan_unreliable"],
                     "month_est": a["month_est"], "season": r["winter"], "traps": t, "notes": n,
                     "saleflow_todo": ["живая выдача 2–3 формулировки (src.radar)", f"niche_inside {r['id']} --month 2026-10",
                                       "жалобы product_deep", "свежие продажи сен–окт"]})
    return pool, seg


def queue(seg: list[dict]) -> list[dict]:
    req = json.load(open(sorted(glob.glob(str(ROOT / "data/processed/niche_requirements_2[0-9][0-9][0-9]-*.json")))[-1], encoding="utf-8"))
    have = {r["id"] for r in seg}
    from src.datastore import products
    out = []
    for r in req:
        if r["id"] in have or "магнит" in str(r.get("flags")).lower() or any(w in str(r.get("root")).lower() for w in CLOTH_ROOTS):
            continue
        if not (products(r["id"], P("data_month"))[0] or []):
            out.append({"id": r["id"], "subject": r["subject"], "root": r.get("root"), "rev_mln": r.get("rev_mln"),
                        "median_price": r.get("median_price"), "verdict": r.get("verdict", "")[:2]})
    return sorted(out, key=lambda x: -(x["rev_mln"] or 0))


def render(pool: list[dict], q: list[dict], src: str) -> str:
    today = dt.date.today()
    from src.coverage import gate
    ok, cov = gate()
    lines = [f"# Копилка ниш — {today}", "",
             f"**Покрытие:** {cov}", ""] + ([] if ok else [
             "**ПРЕДВАРИТЕЛЬНО, НЕ РЕКОМЕНДАЦИЯ:** проверены не все ниши — порядок ниже не выбор ниши, а очередь проверки.", ""]) + [
             f"Источник: `{Path(src).name}` (Saleflow, {P('data_month')} — предварительно; ¥ = 11 % цены [допущение]). "
             f"Ниш в копилке: {len(pool)} (" + ", ".join(f"{s} {sum(p['status'] == s for p in pool)}" for s in STATUSES) + "). "
             f"Ниш без данных (докачать): {len(q)}.", "",
             f"Колонки: лучший ценовой сегмент ниши; новички = карточки с {P('newcomer_from')}, P25 — их продажи в месяц (в топ-500 видны "
             f"только выжившие); ₽/мес — прибыль/шт (СПП ≤ {P('pool.econ_spp_cap')} %, ДРР {P('pool.econ_drr')} %) × P25 новичка "
             f"(× зима ≤ {P('pool.winter_cap')}) — **оценка**; «Оценка» = ₽/мес × достоверность (A 1 · B 0,85 · C 0,7) × рост. "
             "Достоверность D = мало данных, в рейтинг не идёт.", ""]
    for st in STATUSES:
        rows = [p for p in pool if p["status"] == st]
        if not rows:
            continue
        lines += [f"## {st} ({len(rows)})", "",
                  "| id | Ниша | Сегмент | Цена | Карточек / новичков | P25 | Топ-1 / топ-6 | Маржа (СПП≤18 / 0) | ₽/мес | Оценка | Дост. | Метки рынка | Пометки |",
                  "|---:|---|---|---:|---|---:|---|---|---:|---:|---|---|---|"]
        for p in rows:
            m = "; ".join(p["traps"] + p["notes"]) or "—"
            lab = "; ".join(x.split(":")[0] for x in p["labels"]) or "—"
            lines.append(f"| {p['id']} | {p['subject']} | {p['band']} | {p['buyer']} ₽ | {p['cards']} / {p['new']} | {p['new_q']} | "
                         f"{p['top1']} / {p['top6']} % | {p['margin15']} / {p['margin_spp0']} % | {p['month_est']:,} | {p['score']:,} | "
                         f"{p['grade']} | {lab} | {m} |".replace(",", " "))
        lines.append("")
    lines += ["## Когда вернётся Saleflow — порядок", "",
              "1. Докачать ниши без данных (очередь `data/processed/niche_collect_queue_<дата>.json`, сначала крупные по выручке).",
              "2. `python -m src.screen_white --all` → `python -m src.niche_pool` (копилка обновится).",
              "3. ПРОВЕРИТЬ / ПРОВЕРИТЬ ¥: закрыть пометки (trends — сезон и рост, ¥ 1688, объём); КАНДИДАТ по оценке: живая выдача (`src.radar`), "
              "жалобы, экономика → `/analiz` → `/reshenie`.", "",
              f"## Очередь на докачку — топ-40 из {len(q)} (по выручке ниши)", "",
              "| id | Ниша | Корень | Выручка, млн ₽ | Медиана цены | Документы |", "|---:|---|---|---:|---:|---|"]
    lines += [f"| {x['id']} | {x['subject']} | {x['root']} | {x['rev_mln']} | {x['median_price']} | {x['verdict']} |" for x in q[:40]]
    lines += ["", "Следующий шаг: новый токен Saleflow → шаг 1 очереди."]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src")
    ap.add_argument("--min-month", type=int, default=P("pool.min_month"))
    a = ap.parse_args()
    src = a.src or sorted(glob.glob(str(ROOT / "data/processed/screen_white_*_all.json")))[-1]
    pool, seg = build(src, a.min_month)
    q = queue(seg)
    today = dt.date.today()
    json.dump(pool, open(ROOT / f"data/processed/niche_pool_{today}.json", "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(q, open(ROOT / f"data/processed/niche_collect_queue_{today}.json", "w", encoding="utf-8"), ensure_ascii=False)
    out = ROOT / f"reports/niche_pool_{today}.md"
    out.write_text(render(pool, q, src), encoding="utf-8")
    c = {s: sum(p["status"] == s for p in pool) for s in STATUSES}
    print(f"копилка: {len(pool)} ниш {c}; без данных (докачать): {len(q)} → {out.relative_to(ROOT)}")
    for p in [p for p in pool if p["status"] in ("КАНДИДАТ", "ПРОВЕРИТЬ")][:25]:
        print(f"  {p['status']:<9} {p['id']:>5} {p['subject'][:28]:<28} {p['band']:>9} {p['buyer']:>5} ₽ P25 {p['new_q']:>5} "
              f"топ1 {p['top1']:>2}% топ6 {p['top6']:>3}% {p['grade']} → {p['score']:>8} (₽/мес {p['month_est']})")


if __name__ == "__main__":
    main()

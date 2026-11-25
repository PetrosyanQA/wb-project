"""Проверка меток роста на прошлом (аудит 26.11): срез на прошлую дату → метка → что стало за 12 мес после. 0 запросов.

    python -m src.backtest                       # срезы 2024-07 и 2025-07 по всем нишам с помесячным рядом (niche_deep trends)
    python -m src.backtest --cutoff 2024-01 --cutoff 2025-01

На срезе — только данные до даты (score.growth(sid, end=срез)): метки РАСТУЩАЯ / ПОЗДНО / без метки.
Исход — следующие 12 мес к предыдущим 12: продажи ниши и продажи на продавца (то, что достанется новичку).
Попадание: РАСТУЩАЯ → продажи на продавца не упали больше чем на 10 %; ПОЗДНО → продажи на продавца упали.
Сравнение с базой (ниши без метки): метка полезна, только если она лучше базы. Ниже 60 % попаданий — метке не доверять.
Ограничение: ряд есть у ~116 ниш (те, что раньше разбирались) — выборка не случайная; Saleflow-оценки продаж.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
from pathlib import Path

from src import score

ROOT = Path(__file__).resolve().parents[1]


def window(by: dict, end: str, k: int) -> tuple[float, float] | None:
    ms = score.months_back(end, k)
    if not all(by.get(m) for m in ms):
        return None
    return sum(by[m]["sales"] for m in ms), sum(by[m]["sellers"] / by[m]["n"] for m in ms) / k


def outcome(sid: int, cutoff: str) -> dict | None:
    by = score.monthly(sid)
    y, m = map(int, cutoff.split("-"))
    after_end = f"{y + 1}-{m:02d}"
    a, b = window(by, after_end, 12), window(by, cutoff, 12)
    if not (a and b and b[0] and b[1]):
        return None
    sales_g = a[0] / b[0] - 1
    per_g = (a[0] / a[1]) / (b[0] / b[1]) - 1
    return {"sales_12m": round(sales_g, 2), "per_seller_12m": round(per_g, 2)}


def label_at(sid: int, cutoff: str) -> str | None:
    g = score.growth(sid, cutoff)
    if not g:
        return None
    names = {k for k, _ in score.labels({"cards": 0}, g, None, None)}
    return "ПОЗДНО" if "ПОЗДНО" in names else "РАСТУЩАЯ" if "РАСТУЩАЯ" in names else "—"


def run(cutoffs: list[str]) -> dict:
    ids = sorted(int(os.path.basename(f)[7:-5]) for f in glob.glob(str(ROOT / "data/raw/saleflow/niche_deep/trends_*.json")))
    res = {}
    for c in cutoffs:
        rows = []
        for sid in ids:
            lab, out = label_at(sid, c), outcome(sid, c)
            if lab and out:
                rows.append({"id": sid, "label": lab, **out})
        res[c] = rows
    return res


def summary(rows: list[dict]) -> dict:
    def share(xs, cond):
        return round(sum(cond(x) for x in xs) / len(xs) * 100) if xs else None
    grow = [r for r in rows if r["label"] == "РАСТУЩАЯ"]
    late = [r for r in rows if r["label"] == "ПОЗДНО"]
    base = [r for r in rows if r["label"] == "—"]
    ok_grow = lambda r: r["per_seller_12m"] >= -0.10                         # noqa: E731
    ok_late = lambda r: r["per_seller_12m"] < 0                              # noqa: E731
    return {"n": len(rows),
            "РАСТУЩАЯ": {"n": len(grow), "hit_pct": share(grow, ok_grow), "base_pct": share(base, ok_grow)},
            "ПОЗДНО": {"n": len(late), "hit_pct": share(late, ok_late), "base_pct": share(base, ok_late)}}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--cutoff", action="append")
    a = ap.parse_args()
    res = run(a.cutoff or ["2024-07", "2025-07"])
    for c, rows in res.items():
        s = summary(rows)
        print(f"срез {c}: ниш с рядом и исходом {s['n']}")
        for k in ("РАСТУЩАЯ", "ПОЗДНО"):
            v = s[k]
            verdict = ("—" if v["hit_pct"] is None else "✅ лучше базы" if v["hit_pct"] >= 60 and v["hit_pct"] > (v["base_pct"] or 0)
                       else "⚠️ не лучше базы / < 60 %")
            print(f"  {k:<9} ниш {v['n']:>3}: попаданий {v['hit_pct']} % против базы {v['base_pct']} % → {verdict}")


if __name__ == "__main__":
    main()

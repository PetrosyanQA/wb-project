"""Покрытие рынка: «проверено N из M» (решение пользователя 26.11: ни одной рекомендации, пока не разобраны ВСЕ ниши). 0 запросов.

    python -m src.coverage                 # N из M, чего не хватает, сколько дней сбора осталось
    python -m src.coverage --missing 20    # + первые 20 ниш без данных

M — все ниши мастер-списка (data/processed/niche_master_*.json) без исключений пользователя (config/project.yaml →
excluded_roots, banned_words: одежда, обувь, бельё, магниты). Ниша проверена, если у неё есть:
  1) карточки за data_month (топ-500, датастор) и 2) помесячный ряд, покрывающий data_month и 12 мес до него (trends).
gate() — единственная точка, через которую код и агенты узнают, можно ли называть новую нишу: N < M → нельзя.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import sys
from pathlib import Path

from src.datastore import has_products
from src.project_cfg import get as P

ROOT = Path(__file__).resolve().parents[1]


def universe(master: list[dict] | None = None) -> list[dict]:
    """M: ниши мастер-списка без исключений пользователя (повторная проверка, даже если мастер их уже убрал)."""
    if master is None:
        f = sorted(glob.glob(str(ROOT / "data/processed/niche_master_2*.json")))
        master = json.load(open(f[-1], encoding="utf-8")) if f else []
    roots, banned = P("excluded_roots") or [], P("banned_words") or []
    return [m for m in master if not any(r in str(m.get("root") or "").lower() for r in roots)
            and not any(b in f"{m.get('subject')} {m.get('flags')}".lower() for b in banned)]


def has_trends(sid: int, month: str | None = None) -> bool:
    """Ряд по месяцам покрывает data_month и 12 мес до него (нужно для сезона и сравнения год к году)."""
    from src.score import monthly, months_back
    by = monthly(sid)
    return bool(by) and all(by.get(m) for m in months_back(month or str(P("data_month")), 13))


def status(master: list[dict] | None = None, month: str | None = None) -> dict:
    month = month or str(P("data_month"))
    U = universe(master)
    no_prod, no_trend, done = [], [], []
    for m in U:
        p, t = has_products(m["id"], month), has_trends(m["id"], month)
        if not p:
            no_prod.append(m)
        if not t:
            no_trend.append(m)
        if p and t:
            done.append(m["id"])
    need = len(no_prod) + len(no_trend)                                      # 1 запрос на карточки + 1 на ряд
    per_day = P("budgets.saleflow_daily_collect") or 450
    return {"month": month, "M": len(U), "N": len(done), "pct": round(len(done) / len(U) * 100, 1) if U else 0.0,
            "no_products": len(no_prod), "no_trends": len(no_trend), "requests_left": need,
            "days_left": math.ceil(need / per_day) if need else 0, "missing": [m for m in U if m["id"] not in set(done)]}


def gate(st: dict | None = None) -> tuple[bool, str]:
    """Можно ли называть / рекомендовать новую нишу. Нет — текст для пользователя (без рейтинга)."""
    st = st or status()
    need = P("coverage.required_pct") or 100
    if st["M"] and st["N"] / st["M"] * 100 >= need:
        return True, f"проверено {st['N']} из {st['M']} ниш ({st['month']}) — можно сравнивать и выбирать"
    return False, (f"⛔ решения по новой нише нет: проверено {st['N']} из {st['M']} ниш ({st['pct']} %, {st['month']}); "
                   f"нет карточек у {st['no_products']}, нет ряда по месяцам у {st['no_trends']} → "
                   f"≈ {st['requests_left']} запросов Saleflow, ≈ {st['days_left']} дн. сбора (python -m src.wb collect --full)")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--missing", type=int, default=0)
    a = ap.parse_args()
    st = status()
    print(gate(st)[1])
    for m in st["missing"][:a.missing]:
        print(f"  {m['id']:>6} {str(m.get('subject'))[:40]}")


if __name__ == "__main__":
    main()

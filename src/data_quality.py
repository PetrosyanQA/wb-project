"""Достоверность данных сегмента / ниши: оценка A–D и паспорт выборки (аудит 26.11, R3/R15). 0 запросов.

    python -m src.data_quality 1142            # паспорт и оценка всех сегментов ниши из свежего screen_white_*_all.json

A — можно решать: ≥ 40 карточек, ≥ 10 новичков, сезон и рост известны, ¥ не «врущая» оценка, объём измерен, данные ≤ 60 дней.
B — можно сравнивать: ≥ min_cards карточек, ≥ min_newcomers новичков, сезон известен.
C — только для очереди проверки: выборка достаточна, но сезон / рост неизвестны.
D — МАЛО ДАННЫХ: меньше min_cards карточек или min_newcomers новичков — вывод СЛАБЫЙ, в рейтинг не идёт.
Данные старше 60 дней (data_month) — оценка не выше B: решение только после свежего месяца.
"""
from __future__ import annotations

import datetime as dt
import sys

from src.project_cfg import get as P

GRADES = "ABCD"


def data_age_days(today: dt.date | None = None) -> int:
    """Возраст данных = дней от конца data_month до сегодня."""
    y, m = map(int, str(P("data_month")).split("-"))
    end = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
    return ((today or dt.date.today()) - end).days


def grade(seg: dict, growth_known: bool = False, today: dt.date | None = None) -> tuple[str, list[str]]:
    """Оценка A–D и причины понижения (каждая причина — что именно не так и чем закрыть)."""
    why = []
    cards, new = seg.get("cards") or 0, seg.get("new") or 0
    if cards < P("pool.min_cards"):
        why.append(f"карточек {cards} < {P('pool.min_cards')}")
    if new < P("pool.min_newcomers"):
        why.append(f"новичков {new} < {P('pool.min_newcomers')}")
    if why:
        return "D", why
    g = "A"
    if cards < 40 or new < 10:
        g = "B"
        why.append(f"выборка средняя ({cards} карточек, {new} новичков)")
    if seg.get("winter") is None:
        g = max(g, "C")
        why.append("сезон неизвестен → src.niche_deep collect (≈ 13 запросов Saleflow)")
    if not growth_known:
        g = max(g, "C")
        why.append("рост неизвестен → src.niche_deep collect (≈ 13 запросов Saleflow)")
    if seg.get("yuan_unreliable"):
        g = max(g, "B")
        why.append("¥ = оценка 11 % для техники неверна → реальный ¥ (1688/КП)")
    if seg.get("vol_assumed"):
        g = max(g, "B")
        why.append("объём — допущение 2 л → карточки WB")
    age = data_age_days(today)
    if age > 60:
        g = max(g, "B")
        why.append(f"данным {age} дн. (data_month {P('data_month')}) → свежий месяц (fbs-check)")
    return g, why


def passport(rows_meta: dict) -> str:
    """Строка-паспорт выборки: месяц, источник, лимит, fbs — чтобы не смешивать топ-100 и топ-500 разных месяцев."""
    return (f"месяц {rows_meta.get('month', '?')}, источник {rows_meta.get('source', '?')}, "
            f"лимит {rows_meta.get('limit', '?')}, fbs {rows_meta.get('fbs', '?')}")


def main() -> None:
    import glob
    import json
    from src.score import growth
    sys.stdout.reconfigure(encoding="utf-8")
    sid = int(sys.argv[1])
    segs = [r for r in json.load(open(sorted(glob.glob("data/processed/screen_white_*_all.json"))[-1], encoding="utf-8")) if r["id"] == sid]
    g = growth(sid)
    print(f"ниша {sid}: сегментов {len(segs)}; рост {g or 'неизвестен'}; данным {data_age_days()} дн.")
    for s in segs:
        gr, why = grade(s, True)       # как в src.score: рост — только сведения (backtest 26.11)
        print(f"  {s['band']:>10} {gr}  карточек {s['cards']}, новичков {s['new']} — {'; '.join(why) or 'всё в порядке'}")


if __name__ == "__main__":
    main()

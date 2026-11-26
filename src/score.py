"""Единая оценка ценового сегмента (аудит 26.11): статус, 9 меток рынка, достоверность A–D, оценка ₽/мес. 0 запросов.

    python -m src.score 1142              # оценка всех сегментов ниши (свежий screen_white_*_all.json + мастер-список)

Заменяет разрозненные правила niche_pool / niche_inside: одна функция assess() → один ответ для копилки, досье и агентов.
Метки (каждая — с фактом, из которого получена):
  РАСТУЩАЯ · СЛАБАЯ КОНКУРЕНЦИЯ · НОВИЧКИ УСПЕШНЫ · МОНОПОЛИЯ · ПРОБЕЛ (мало карточек на спрос) ·
  СПРОС > ПРЕДЛОЖЕНИЯ · СПРОС РАСТЁТ · ПОЗДНО (насыщение) · НЕ ПРИБЫЛЬНО
Статусы (по порядку проверки): ЛОВУШКА → МАЛО ДАННЫХ → СЛАБЫЙ СПРОС → НЕ ПРИБЫЛЬНО → ПРОВЕРИТЬ ¥ → МОНОПОЛИЯ → ПОЗДНО → ПРОВЕРИТЬ → КАНДИДАТ.
Оценка для сортировки = ₽/мес (P25 новичка, СПП ≤ 18, ДРР 15, зима ≤ cap) × вес достоверности — не «размер ниши».
Рост — только метка (сведения): `python -m src.backtest` 26.11 показал, что РАСТУЩАЯ не лучше базы; вернуть вес — только после backtest ≥ 60 %.
"""
from __future__ import annotations

import functools
import glob
import json
import sys
from pathlib import Path

from src.data_quality import grade
from src.project_cfg import get as P

ROOT = Path(__file__).resolve().parents[1]
CONF_W = {"A": 1.0, "B": 0.85, "C": 0.7, "D": 0.0}


@functools.lru_cache(maxsize=None)
def monthly(sid: int) -> dict[str, dict]:
    """Помесячный ряд ниши: {"2026-07": {"sales", "sellers", "n"}}; нет файла — {}.
    Источник — самый свежий из trends/<месяц>/<id>.json (src.wb collect --full) и niche_deep/trends_<id>.json."""
    cands = sorted(ROOT.glob(f"data/raw/saleflow/trends/*/{sid}.json")) + [ROOT / f"data/raw/saleflow/niche_deep/trends_{sid}.json"]
    cands = [c for c in cands if c.exists()]
    if not cands:
        return {}
    f = max(cands, key=lambda c: c.stat().st_mtime)
    d = json.load(open(f, encoding="utf-8"))
    by: dict[str, dict] = {}
    for r in (d.get("data") if isinstance(d, dict) else d) or []:
        a = by.setdefault((r.get("label_date") or "")[:7], {"sales": 0, "sellers": 0, "n": 0})
        a["sales"] += r.get("sales") or 0
        a["sellers"] += r.get("sellers_with_sells") or 0
        a["n"] += 1
    return by


def months_back(end: str, k: int) -> list[str]:
    y, mo = map(int, end.split("-"))
    return [f"{y + (mo - i - 1) // 12}-{(mo - i - 1) % 12 + 1:02d}" for i in range(k)]


@functools.lru_cache(maxsize=None)
def growth(sid: int, end: str | None = None) -> dict | None:
    """Рост за год по помесячным продажам Saleflow (niche_deep trends): последние 3 мес к тем же 3 мес год назад.
    sales_yoy — спрос, sellers_yoy — приток продавцов, per_seller_yoy — продажи на продавца. None — нет ряда."""
    by = monthly(sid)
    if not by:
        return None
    last = months_back(end or str(P("data_month")), 3)                   # end — для backtest (срез на прошлую дату)
    prev = [f"{int(x[:4]) - 1}{x[4:]}" for x in last]
    if not all(by.get(x) for x in last + prev):
        return None
    s1, s0 = sum(by[x]["sales"] for x in last), sum(by[x]["sales"] for x in prev)
    v1 = sum(by[x]["sellers"] / by[x]["n"] for x in last)            # среднее число продавцов (ряд может быть недельным)
    v0 = sum(by[x]["sellers"] / by[x]["n"] for x in prev)
    if not (s0 and v0):
        return None
    sy, vy = s1 / s0 - 1, v1 / v0 - 1
    return {"sales_yoy": round(sy, 2), "sellers_yoy": round(vy, 2), "per_seller_yoy": round((1 + sy) / (1 + vy) - 1, 2),
            "period": f"{last[-1]}…{last[0]} к {prev[-1]}…{prev[0]}"}


@functools.lru_cache(maxsize=None)
def master() -> dict:
    f = sorted(glob.glob(str(ROOT / "data/processed/niche_master_2*.json")))
    return {r["id"]: r for r in json.load(open(f[-1], encoding="utf-8"))} if f else {}


def labels(seg: dict, g: dict | None, m: dict | None, niche_per_card: float | None) -> list[tuple[str, str]]:
    """9 меток рынка → [(метка, факт)]. Метки без данных не ставятся (а не ставятся «на всякий случай»)."""
    out = []
    if g:
        if g["sales_yoy"] >= 0.2 and g["per_seller_yoy"] >= 0:
            out.append(("РАСТУЩАЯ", f"продажи {g['sales_yoy']:+.0%} год к году, на продавца {g['per_seller_yoy']:+.0%} ({g['period']})"))
        if g["sales_yoy"] > 0 and g["sales_yoy"] - g["sellers_yoy"] >= 0.15:
            out.append(("СПРОС РАСТЁТ", f"спрос {g['sales_yoy']:+.0%} быстрее продавцов {g['sellers_yoy']:+.0%}"))
        if g["sales_yoy"] < -0.1 or (g["sellers_yoy"] - g["sales_yoy"] >= 0.3 and g["per_seller_yoy"] <= -0.2):
            out.append(("ПОЗДНО", f"продажи {g['sales_yoy']:+.0%}, продавцов {g['sellers_yoy']:+.0%}, на продавца {g['per_seller_yoy']:+.0%}"))
    top1, top6 = seg.get("top1") or 0, seg.get("top6") or 0
    if seg.get("cards", 0) >= P("pool.monopoly_min_cards") and (top6 > P("pool.top6_max") or top1 > P("pool.top1_max")):
        out.append(("МОНОПОЛИЯ", f"топ-1 {top1} %, топ-6 {top6} % на {seg.get('cards')} карточках"))
    elif seg.get("cards", 0) >= P("pool.min_cards") and top6 <= 50 and top1 <= 20:
        out.append(("СЛАБАЯ КОНКУРЕНЦИЯ", f"топ-1 {top1} %, топ-6 {top6} %, продавцов {seg.get('sellers')}"))
    if (seg.get("new") or 0) >= P("pool.min_newcomers") and (seg.get("new_q") or 0) >= P("pool.new_p25_min"):
        out.append(("НОВИЧКИ УСПЕШНЫ", f"{seg['new']} новичков, P25 {seg['new_q']} шт/мес (только выжившие в топ-500)"))
    per_card = (seg.get("sales") or 0) / max(1, seg.get("cards") or 1)
    if niche_per_card and per_card >= 2 * niche_per_card and (seg.get("cards") or 0) < 40:
        out.append(("ПРОБЕЛ", f"{per_card:.0f} продаж на карточку против {niche_per_card:.0f} по нише при {seg.get('cards')} карточках"))
    if m and (m.get("lost_pct") or 0) >= 25 and (m.get("turnover") or 99) <= 12:
        out.append(("СПРОС > ПРЕДЛОЖЕНИЯ", f"упущенная выручка {m['lost_pct']} %, оборачиваемость {m['turnover']} дн. (ниша)"))
    if not seg.get("yuan_unreliable") and ((seg.get("margin15") or 0) < P("dossier.margin_spp18_min")
                                            or (seg.get("margin_spp0") or 0) <= P("dossier.margin_spp0_min")):
        out.append(("НЕ ПРИБЫЛЬНО", f"маржа {seg.get('margin15')} % при СПП ≤ 18, {seg.get('margin_spp0')} % при СПП 0 (ДРР {seg.get('drr')} %)"))
    return out


def month(seg: dict) -> int:
    return seg["month_est_winter"] if seg.get("month_est_winter") is not None else seg.get("month_est") or 0


def assess(seg: dict, traps: list[str] | None = None, niche_per_card: float | None = None) -> dict:
    g = growth(seg["id"])
    m = master().get(seg["id"])
    gr, why = grade(seg, True)          # рост не предсказывает (backtest) → его отсутствие не снижает достоверность
    lab = labels(seg, g, m, niche_per_card)
    names = {x[0] for x in lab}
    if traps:
        status = "ЛОВУШКА"
    elif gr == "D":
        status = "МАЛО ДАННЫХ"
    elif (seg.get("new_q") or 0) < P("pool.new_p25_min"):
        status = "СЛАБЫЙ СПРОС"                     # P25 новичка ниже порога: типичный новичок здесь не продаёт
    elif "НЕ ПРИБЫЛЬНО" in names:
        status = "НЕ ПРИБЫЛЬНО"
    elif seg.get("yuan_unreliable"):
        status = "ПРОВЕРИТЬ ¥"
    elif "МОНОПОЛИЯ" in names:
        status = "МОНОПОЛИЯ"
    elif "ПОЗДНО" in names:
        status = "ПОЗДНО"
    elif seg.get("vol_assumed") or seg.get("winter") is None:
        status = "ПРОВЕРИТЬ"
    else:
        status = "КАНДИДАТ"
    gw = 1.0    # [backtest 26.11] метка РАСТУЩАЯ не предсказала следующие 12 мес (срезы 2023/24/25: не лучше базы) — в оценку не входит
    return {"status": status, "grade": gr, "grade_why": why, "labels": lab, "growth": g,
            "score": round(month(seg) * CONF_W[gr] * gw), "month_est": month(seg)}


def niche_per_card(segs: list[dict]) -> dict[int, float]:
    tot: dict[int, list[int]] = {}
    for s in segs:
        a = tot.setdefault(s["id"], [0, 0])
        a[0] += s.get("sales") or 0
        a[1] += s.get("cards") or 0
    return {k: v[0] / v[1] for k, v in tot.items() if v[1]}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sid = int(sys.argv[1])
    segs = json.load(open(sorted(glob.glob(str(ROOT / "data/processed/screen_white_*_all.json")))[-1], encoding="utf-8"))
    npc = niche_per_card(segs)
    for s in [x for x in segs if x["id"] == sid]:
        a = assess(s, niche_per_card=npc.get(sid))
        print(f"{s['band']:>10} {a['status']:<13} {a['grade']} оценка {a['score']:>8} ₽/мес · "
              + "; ".join(f"{k}: {v}" for k, v in a["labels"]) + (f" · понижено: {'; '.join(a['grade_why'])}" if a["grade_why"] else ""))


if __name__ == "__main__":
    main()

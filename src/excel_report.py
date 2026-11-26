"""Excel-отчёт по ВСЕМ нишам (решение пользователя 27.11): сезон, помесячные продажи, монополия, документы, экономика, статус и «почему».

    python -m src.excel_report                    # построить reports/WB_<data_month>_<дата>.xlsx и скопировать в Google Drive (wb.xlsx)
    python -m src.excel_report --check [файл]     # независимая проверка: пересчёт из сырых файлов по 30 случайным нишам (+437, 1142)
    python -m src.excel_report --query "Կարգավիճակ=КАНДИДАТ;ЧЗ=нет"   # выборка строк из листа «1 Բոլոր նիշաները» последнего файла
    python -m src.excel_report --columns          # заголовки листа 1 (для --query)

0 запросов Saleflow: только файлы проекта. Правила точности:
  • число берётся ТОЛЬКО из файла проекта (источник каждой колонки — лист «7 Աղբյուրներ», он строится из тех же описаний колонок);
  • нет данных → «—» и причина (колонка «Բացակա տվյալներ»), никогда не 0 и не оценка «из головы»;
  • шапка: data_month, возраст данных, покрытие «проверено N из M»; N < M → красная пометка «ՆԱԽՆԱԿԱՆ, ՈՉ ԱՌԱՋԱՐԿ»;
  • названия продавцов не выводятся (CLAUDE.md: только доли и SKU).
Заголовки — по-армянски, названия ниш — как в Saleflow (по-русски).
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import json
import os
import random
import shutil
import statistics
import sys
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
DASH = "—"
HEADER_ROW = 4                       # строки 1–3: шапка и пометка «предварительно»
S0, S1, S2, S3, S4, S5, S6, S7 = ("0 Ամփոփում", "1 Բոլոր նիշաները", "2 Սեզոնայնություն", "3 Սեգմենտներ",
                                  "4 Մենաշնորհ", "5 Փաստաթղթեր", "6 Dossier", "7 Աղբյուրներ")
STATUS_FILL = {"КАНДИДАТ": "C6EFCE", "ПРОВЕРИТЬ": "FFEB9C", "ПРОВЕРИТЬ ¥": "FFEB9C", "МОНОПОЛИЯ": "FFC7CE", "ПОЗДНО": "FFC7CE",
               "НЕ ПРИБЫЛЬНО": "FFC7CE", "СЛАБЫЙ СПРОС": "F8CBAD", "МАЛО ДАННЫХ": "EDEDED", "ЛОВУШКА": "FFC7CE",
               "ОТСЕЯНО": "EDEDED", "НЕТ СЕГМЕНТА": "EDEDED", "НЕТ ДАННЫХ": "D9D9D9"}
STATUS_HELP = {
    "КАНДИДАТ": "Ստացել է բոլոր ստուգումները (մարժա, մենաշնորհ, նորեկներ, սեզոն, ծավալ). արժե խորացված վերլուծել։",
    "ПРОВЕРИТЬ": "Սեզոնը կամ ծավալը անհայտ է. պակասող տվյալը փակել (collect --full / քարտերի չափսեր)։",
    "ПРОВЕРИТЬ ¥": "Տեխնիկա. ¥ = գնի 11 % գնահատականը ճիշտ չէ, պետք է իրական ¥ (1688 / КП)։",
    "МОНОПОЛИЯ": "Top-1 > 35 % կամ top-6 > 65 % (≥ 5 քարտ)։ Նորեկի համար տեղ չկա։",
    "ПОЗДНО": "Վաճառողները աճում են ավելի արագ, քան վաճառքները. շուկա մտնելը ուշ է։",
    "НЕ ПРИБЫЛЬНО": "Մարժան < 18 % (СПП ≤ 18) կամ ≤ 0 (СПП 0)։",
    "СЛАБЫЙ СПРОС": "Նորեկի P25 < 20 հատ/ամիս. տիպիկ նորեկը չի վաճառում։",
    "МАЛО ДАННЫХ": "< 20 քարտ կամ < 5 նորեկ. եզրակացությունը թույլ է, վարկանիշում չկա։",
    "ЛОВУШКА": "Ծավալուն / սեզոնային / բրենդային էլեկտրոնիկա / գրքեր (կանոն՝ թակարդ)։",
    "ОТСЕЯНО": "Սեգմենտները չանցան նախնական ընտրությունը. պատճառը «Ինչու» սյունակում։",
    "НЕТ СЕГМЕНТА": "Top-500-ում չկա ≥ 5 վաճառված քարտ ունեցող գնային շերտ. մանր նիշա։",
    "НЕТ ДАННЫХ": "Չկան քարտեր data_month-ի համար → python -m src.wb collect --full։"}
GRADE_HELP = {"A": "Վստահելի. ≥ 40 քարտ, ≥ 10 նորեկ, սեզոնը հայտնի։", "B": "Ընդունելի, պայմանով (նմուշը փոքր է / ¥ կամ ծավալը գնահատական / տվյալները հին)։",
              "C": "Միայն հերթի համար (սեզոնը կամ ծավալը անհայտ)։", "D": "Քիչ տվյալ. որոշում չենք կայացնում։", "—": "Գնահատված չէ։"}


# ───────────────────────────────── источники ─────────────────────────────────
@dataclass
class Sources:
    month: str
    universe: list[dict]                                # M: строки мастер-списка (без одежды, обуви, белья, магнитов)
    master: dict[int, dict]
    pool: dict[int, dict]                               # ответ по КАЖДОЙ нише M (src.niche_pool)
    segs: dict[int, list[dict]]                         # ценовые сегменты (src.screen_white)
    req: dict[int, dict]                                # документы (niche_requirements)
    season: dict[int, dict]                             # старый сезонный индекс 2024–25 (241 ниша)
    monthly: Callable[[int], dict]                      # помесячный ряд ниши (Saleflow trends)
    products: Callable[[int], tuple]                    # (карточки топ-500 | None, meta)
    winter: Callable[[int], float | None]
    assess: Callable[[dict], tuple[str, str]]           # (статус, достоверность) сегмента
    coverage: dict
    gate: tuple[bool, str]
    decision: dict
    growth: Callable[[int], dict | None] = lambda sid: None      # рост год к году по ряду (src.score.growth)
    dossiers: list[dict] = field(default_factory=list)
    skeptic: dict[int, str] = field(default_factory=dict)
    cfg: dict = field(default_factory=dict)
    age_days: int | None = None
    today: dt.date = field(default_factory=dt.date.today)

    @cached_property
    def months(self) -> list[str]:
        """data_month и 12 предыдущих, по возрастанию."""
        y, m = map(int, self.month.split("-"))
        out = []
        for i in range(13):
            k = y * 12 + (m - 1) - i
            out.append(f"{k // 12}-{k % 12 + 1:02d}")
        return out[::-1]


def _latest(pattern: str) -> str | None:
    f = sorted(glob.glob(str(ROOT / pattern)))
    return f[-1] if f else None


def _jload(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_sources() -> Sources:
    """Реальные источники проекта. Тяжёлые модули подключаются здесь, чтобы тесты работали на синтетике."""
    from src import coverage, data_quality, datastore, decision, niche_pool, score
    from src.project_cfg import get as P
    month = str(P("data_month"))
    U = coverage.universe()
    pool_f, seg_f = _latest("data/processed/niche_pool_2*.json"), _latest("data/processed/screen_white_*_all.json")
    segs: dict[int, list] = collections.defaultdict(list)
    for s in _jload(seg_f):
        segs[int(s["id"])].append(s)
    npc = score.niche_per_card([s for v in segs.values() for s in v])
    req_f, ses_f = _latest("data/processed/niche_requirements_2[0-9][0-9][0-9]-*.json"), _latest("data/processed/all_niches_season_*.json")
    sw = {}

    def winter(sid):
        if "m" not in sw:
            from src import screen_white
            sw["m"] = screen_white
        return sw["m"].winter_factor(sid, month)

    def assess(seg):
        a = score.assess(seg, niche_pool.tags(seg), npc.get(seg["id"]))
        return a["status"], a["grade"]

    skeptic = {}
    for f in glob.glob(str(ROOT / "reports/analyst/skeptic_*_*.md")):
        try:
            sid = int(Path(f).name.split("_")[1])
            line = next((x for x in open(f, encoding="utf-8").read().splitlines() if "ердикт" in x), "")
            skeptic[sid] = line.replace("*", "").replace("#", "").strip()[:160] or DASH
        except (ValueError, OSError):
            continue
    dossiers = {}
    for f in sorted(glob.glob(str(ROOT / "data/processed/dossier_*_*.json"))):
        d = _jload(f)
        if isinstance(d, dict) and d.get("sid"):
            dossiers[int(d["sid"])] = d                       # сортировка по имени → в конце самый свежий по дате
    st = coverage.status()
    return Sources(
        month=month, universe=U, master={int(m["id"]): m for m in U}, pool={int(p["id"]): p for p in _jload(pool_f)}, segs=dict(segs),
        req={int(r["id"]): r for r in _jload(req_f)} if req_f else {}, season={int(r["id"]): r for r in _jload(ses_f)} if ses_f else {},
        monthly=score.monthly, growth=score.growth, products=lambda sid: datastore.products(sid, month), winter=winter, assess=assess,
        coverage=st, gate=coverage.gate(st), decision=decision.decide(decision.load()), dossiers=list(dossiers.values()), skeptic=skeptic,
        cfg={k: P(f"pool.{k}") for k in ("top1_max", "top6_max", "monopoly_min_cards", "min_cards", "min_newcomers")},
        age_days=data_quality.data_age_days())


# ───────────────────────────────── расчёты ─────────────────────────────────
def monopoly_stats(rows: list[dict] | None, cfg: dict) -> dict | None:
    """Доли продавцов по продажам топ-500 (только карточки с продажами). Имена продавцов наружу не отдаём."""
    if not rows:
        return None
    by: collections.Counter = collections.Counter()
    cards = 0
    for r in rows:
        s = r.get("sales") or 0
        if s > 0:
            by[r.get("seller") or f"#{r.get('id')}"] += s
            cards += 1
    total = sum(by.values())
    if not total:
        return None
    sh = sorted((v / total * 100 for v in by.values()), reverse=True)
    top1, top3, top6 = sh[0], sum(sh[:3]), sum(sh[:6])
    hhi = sum((x / 100) ** 2 for x in sh) * 10000
    if cards < cfg.get("monopoly_min_cards", 5):
        label = "ՏՎՅԱԼՆԵՐԸ ՔԻՉ ԵՆ"
    elif top6 > cfg.get("top6_max", 65) or top1 > cfg.get("top1_max", 35):
        label = "ՄԵՆԱՇՆՈՐՀ"
    elif top6 <= 50 and top1 <= 20:
        label = "ԹՈՒՅԼ ՄՐՑԱԿՑՈՒԹՅՈՒՆ"
    else:
        label = "ՄԻՋԻՆ ՄՐՑԱԿՑՈՒԹՅՈՒՆ"
    return {"cards": cards, "sellers": len(by), "top1": round(top1, 1), "top3": round(top3, 1), "top6": round(top6, 1),
            "hhi": round(hhi), "label": label}


class Row:
    """Всё, что известно о нише из файлов проекта (ленивые вычисления, один объект на нишу)."""

    def __init__(self, s: Sources, sid: int):
        self.s, self.sid = s, sid
        self.m, self.p = s.master.get(sid) or {}, s.pool.get(sid) or {}
        self.rq, self.ix = s.req.get(sid) or {}, s.season.get(sid)
        self.seg = next((x for x in s.segs.get(sid, []) if x.get("band") == self.p.get("band")), {})

    def get(self, key: str):
        """Поле из niche_pool; нет там (ОТСЕЯНО …) — из строки того же ценового сегмента screen_white (тот же файл-источник расчёта)."""
        v = self.p.get(key)
        return self.seg.get(key) if v is None else v

    def scored(self) -> bool:
        """Оценка (score) есть только у ранжируемых сегментов: статус из оценки и достоверность A–C. Иначе «не оценена», а не 0."""
        return (self.p.get("status") not in (None, "ОТСЕЯНО", "НЕТ СЕГМЕНТА", "НЕТ ДАННЫХ")) and self.p.get("grade") in ("A", "B", "C")

    @cached_property
    def series(self) -> list[float | None]:
        by = self.s.monthly(self.sid) or {}
        return [((by.get(m) or {}).get("sales")) or None for m in self.s.months]

    @cached_property
    def idx_by_month(self) -> dict[str, float] | None:
        return {k: v for k, v in (self.ix or {}).get("index", {}).items() if v} or None

    @cached_property
    def season(self) -> dict:
        """Сезонность: приоритет — помесячный ряд (штуки), иначе старый индекс 2024–25 (без штук). Ничего не выдумываем."""
        have = [v for v in self.series if v]
        out = {"src": DASH, "peak": DASH, "low": DASH, "amp": DASH, "idx": [None] * 13}
        if len(have) >= 12:
            mx, mn = max(have), min(have)
            out.update(src="Saleflow trends" + ("" if len(have) == 13 else f" ({len(have)}/13 ամիս)"),
                       peak=self.s.months[self.series.index(mx)], low=self.s.months[self.series.index(mn)],
                       amp=round(mx / mn, 2) if mn else DASH)
            mean = sum(have) / len(have)
            out["idx"] = [round(v / mean * 100) if v else None for v in self.series]
        elif self.idx_by_month and len(self.idx_by_month) >= 12:
            ix = self.idx_by_month
            mean = sum(ix.values()) / len(ix)
            out.update(src="սեզոնային ինդեքս 2024–25 (առանց հատերի)", peak=f"{int(max(ix, key=ix.get))}-րդ ամիս",
                       low=f"{int(min(ix, key=ix.get))}-րդ ամիս", amp=round(max(ix.values()) / min(ix.values()), 2))
            out["idx"] = [round(ix[m[5:7]] / mean * 100) if ix.get(m[5:7]) else None for m in self.s.months]
        return out

    @cached_property
    def mono(self) -> dict | None:
        rows, meta = self.s.products(self.sid)
        r = monopoly_stats(rows, self.s.cfg)
        if r:
            r["sample"] = f"top-{meta.get('limit') or '?'}"
        return r

    @cached_property
    def winter(self):
        v = self.s.winter(self.sid)
        return DASH if v is None else v

    def num(self, key: str, scale: float = 1.0, nd: int = 2):
        v = self.get(key)
        return DASH if v is None else round(v * scale, nd) if isinstance(v, float) else v

    @cached_property
    def growth(self) -> dict:
        return self.s.growth(self.sid) or {}

    def reason(self) -> str:
        p = self.p
        if p.get("why"):
            return "; ".join(list(p.get("traps") or []) + list(p["why"])) + " (բոլոր շերտերը՝ թերթ 3)"
        parts = ([f"թակարդ: {', '.join(p['traps'])}"] if p.get("traps") else []) + list(p.get("labels") or [])
        if p.get("grade_why"):
            parts.append("վստահելիությունը իջել է. " + "; ".join(p["grade_why"]))
        return " | ".join(parts) or DASH

    def gaps(self) -> str:
        g = []
        if not self.p.get("band"):
            g.append("սեգմենտ/քարտեր չկան")
        if self.season["src"] == DASH:
            g.append("ամսական շարք չկա")
        elif self.season["src"].startswith("սեզոնային"):
            g.append("ամսական շարք չկա (միայն հին ինդեքս)")
        if not self.rq:
            g.append("փաստաթղթերի տվյալ չկա")
        if self.mono is None:
            g.append("մենաշնորհի տվյալ չկա")
        return "; ".join(g) or DASH

    def permitted(self) -> str:
        flags = str(self.rq.get("flags") or "").lower()
        if not self.rq:
            return DASH
        if "магнит" in flags:
            return "ԱՐԳԵԼՎԱԾ (մագնիս)"
        return "ԹՈՒՅԼԱՏՐՎԱԾ" if str(self.rq.get("verdict") or "").startswith("🟢") else "ԹՈՒՅԼԱՏՐՎԱԾ, ձևակերպել"


@dataclass
class Col:
    header: str
    src: str
    get: Callable
    fmt: str | None = None
    width: int = 12


def _d(v):
    return DASH if v is None or v == "" else v


def cols_main(s: Sources) -> list[Col]:
    M = "niche_master_*.json"
    P_ = "niche_pool_*.json"
    return [
        Col("id", M + " → id", lambda r: r.sid, width=8),
        Col("Նիշա", M + " → subject", lambda r: r.m.get("subject"), width=34),
        Col("Կատեգորիա", M + " → root", lambda r: _d(r.m.get("root")), width=24),
        Col("Կարգավիճակ", P_ + " → status (src.score)", lambda r: r.p.get("status") or DASH, width=15),
        Col("Ինչու", P_ + " → labels / grade_why / why / traps", lambda r: r.reason(), width=70),
        Col("Նիշայի մակարդակ", M + " → status", lambda r: _d(r.m.get("status")), width=14),
        Col("Վստահելիություն A–D", P_ + " → grade (src.data_quality)", lambda r: r.p.get("grade") or DASH, width=10),
        Col("Գնահատական", P_ + " → score = ₽/ամիս × վստահելիություն (ОТСЕЯНО / D → «—»՝ չի վարկանիշավորվում)", lambda r: r.num("score") if r.scored() else DASH, "#,##0", 12),
        Col("₽/ամիս (գնահատական)", P_ + " → month_est = շահույթ/հատ × նորեկի P25 × ձմռան գործակից (≤1,5)", lambda r: r.num("month_est"), "#,##0", 14),
        Col("Գնային շերտ ₽", P_ + " → band", lambda r: _d(r.p.get("band")), width=11),
        Col("Գին (գնորդի) ₽", P_ + " → buyer", lambda r: r.num("buyer"), "#,##0", 11),
        Col("Քարտեր", P_ + " → cards (վաճառքով քարտեր շերտում)", lambda r: r.num("cards"), "0", 8),
        Col("Նորեկներ", P_ + " → new (1–6 ամսական քարտեր)", lambda r: r.num("new"), "0", 9),
        Col("Նորեկի P25 հատ/ամիս", P_ + " → new_q (P25, միայն top-500-ի վերապրողներ)", lambda r: r.num("new_q"), "0", 11),
        Col("Նորեկի P50 հատ/ամիս", P_ + " → new_p50", lambda r: r.num("new_p50"), "0", 11),
        Col("Top-1 վաճառող %", P_ + " → top1 (շերտում)", lambda r: r.num("top1"), "0", 10),
        Col("Top-6 վաճառող %", P_ + " → top6 (շերտում)", lambda r: r.num("top6"), "0", 10),
        Col("Վաճառողներ շերտում", P_ + " → sellers", lambda r: r.num("sellers"), "0", 10),
        Col("Մարժա % (СПП ≤ 18, ДРР 15)", P_ + " → margin15", lambda r: r.num("margin15"), "0.0", 12),
        Col("Մարժա % (СПП 0)", P_ + " → margin_spp0", lambda r: r.num("margin_spp0"), "0.0", 11),
        Col("Buyout %", P_ + " → buyout; չկա → " + M + " → buyout", lambda r: r.get("buyout") if r.get("buyout") is not None else _d(r.m.get("buyout")), "0", 9),
        Col("Կոմիսիա % (FBS, կաբինետ AM)", P_ + " → com (WB API)", lambda r: r.num("com"), "0", 11),
        Col("СПП % (մրցակիցներ, Evirma)", P_ + " → spp", lambda r: r.num("spp"), "0", 11),
        Col("Ծավալ լ", P_ + " → vol", lambda r: r.num("vol"), "0.00", 9),
        Col("Ձմռան գործակից (դեկ–փետր / data_month)", "screen_white.winter_factor: ամսական շարք, չկա → սեզոնային ինդեքս", lambda r: r.winter, "0.00", 12),
        Col("Գագաթնակետի ամիս", "սեզոնային շարքի max (թերթ 2)", lambda r: r.season["peak"], width=13),
        Col("Ամենաթույլ ամիս", "սեզոնային շարքի min (թերթ 2)", lambda r: r.season["low"], width=13),
        Col("Ամպլիտուդ ×", "max / min ամսական վաճառք (թերթ 2)", lambda r: r.season["amp"], "0.0", 10),
        Col("Սեզոնի աղբյուր", "Saleflow trends / սեզոնային ինդեքս 2024–25", lambda r: r.season["src"], width=24),
        Col("Վաճառքի աճ % (3 ամիս / նույնը մեկ տարի առաջ)", "score.growth(sid) → sales_yoy (ամսական շարք)",
            lambda r: round(r.growth["sales_yoy"] * 100) if r.growth.get("sales_yoy") is not None else DASH, "0", 13),
        Col("Վաճառողների աճ %", "score.growth(sid) → sellers_yoy", lambda r: round(r.growth["sellers_yoy"] * 100) if r.growth.get("sellers_yoy") is not None else DASH, "0", 11),
        Col("Եկամուտ մլն ₽/ամիս (նիշա)", M + " → rev_mln", lambda r: _d(r.m.get("rev_mln")), "#,##0.0", 12),
        Col("Վաճառք հատ/ամիս (նիշա)", M + " → sales", lambda r: _d(r.m.get("sales")), "#,##0", 12),
        Col("Վաճառք ունեցող վաճառողներ (նիշա)", M + " → sellers", lambda r: _d(r.m.get("sellers")), "#,##0", 12),
        Col("Վաճառք մեկ վաճառողին", M + " → per_seller", lambda r: _d(r.m.get("per_seller")), "#,##0", 11),
        Col("Բաց թողած եկամուտ %", M + " → lost_pct", lambda r: _d(r.m.get("lost_pct")), "0.0", 11),
        Col("Շրջանառություն օր", M + " → turnover", lambda r: _d(r.m.get("turnover")), "0", 10),
        Col("Նոր քարտեր % (նիշա)", M + " → new_items_pct", lambda r: _d(r.m.get("new_items_pct")), "0.0", 10),
        Col("Մենաշնորհ (top-500, նիշա)", "datastore.products(data_month) → src.excel_report.monopoly_stats", lambda r: (r.mono or {}).get("label", DASH), width=22),
        Col("Փաստաթղթեր", "niche_requirements_*.json → docs", lambda r: _d(r.rq.get("docs")), width=42),
        Col("ЧЗ", "niche_requirements_*.json → chz", lambda r: _d(r.rq.get("chz")), width=9),
        Col("Թույլատրվածություն", "niche_requirements_*.json → flags, verdict (մագնիս = արգելված)", lambda r: r.permitted(), width=22),
        Col("Դրոշակներ", "niche_requirements_*.json → flags", lambda r: _d(r.rq.get("flags")), width=30),
        Col("Հաջորդ քայլ", M + " → todo", lambda r: _d(r.m.get("todo")), width=46),
        Col("Բացակա տվյալներ", "հաշվարկված. որ աղբյուրներ չկան այս նիշայի համար", lambda r: r.gaps(), width=40),
    ]


def cols_season(s: Sources) -> list[Col]:
    cs = [Col("id", "niche_master_*.json → id", lambda r: r.sid, width=8), Col("Նիշա", "niche_master_*.json → subject", lambda r: r.m.get("subject"), width=34),
          Col("Կարգավիճակ", "niche_pool_*.json → status", lambda r: r.p.get("status") or DASH, width=14),
          Col("Աղբյուր", "Saleflow trends / սեզոնային ինդեքս 2024–25", lambda r: r.season["src"], width=24)]
    for i, m in enumerate(s.months):
        cs.append(Col(m, f"score.monthly(sid)[{m}].sales — վաճառք հատ/ամիս (Saleflow trends)",
                      (lambda i: lambda r: r.series[i] if r.series[i] else DASH)(i), "#,##0", 9))
    cs += [Col("Գագաթնակետ", "max ամսական վաճառք", lambda r: r.season["peak"], width=12), Col("Ամենաթույլ", "min ամսական վաճառք", lambda r: r.season["low"], width=12),
           Col("Ամպլիտուդ ×", "max / min", lambda r: r.season["amp"], "0.0", 10),
           Col("Ձմռան գործակից", "screen_white.winter_factor", lambda r: r.winter, "0.00", 10)]
    for i, m in enumerate(s.months):
        cs.append(Col(f"Ինդեք {m}", f"ամսվա վաճառք / 13 ամսվա միջինը × 100 (միջին = 100); հին ինդեքսի դեպքում՝ ըստ օրացուցային ամսվա",
                      (lambda i: lambda r: r.season["idx"][i] if r.season["idx"][i] is not None else DASH)(i), "0", 8))
    return cs


def cols_mono(s: Sources) -> list[Col]:
    g = lambda k: lambda r: (r.mono or {}).get(k, DASH)                                    # noqa: E731
    return [Col("id", "niche_master_*.json → id", lambda r: r.sid, width=8), Col("Նիշա", "niche_master_*.json → subject", lambda r: r.m.get("subject"), width=34),
            Col("Վաճառքով քարտեր", "top-500 → քարտեր sales > 0", g("cards"), "0", 11), Col("Վաճառողներ", "top-500 → տարբեր վաճառողներ", g("sellers"), "0", 11),
            Col("Top-1 %", "top-500 → ամենամեծ վաճառողի մասնաբաժինը վաճառքում", g("top1"), "0.0", 9), Col("Top-3 %", "top-500 → 3 խոշորագույնների մասնաբաժինը", g("top3"), "0.0", 9),
            Col("Top-6 %", "top-500 → 6 խոշորագույնների մասնաբաժինը", g("top6"), "0.0", 9), Col("HHI", "Σ(մասնաբաժին²) × 10 000 (> 2 500 = բարձր կենտրոնացում)", g("hhi"), "#,##0", 9),
            Col("Պիտակ", "շեմեր. project.yaml → pool.top1_max / top6_max / monopoly_min_cards", g("label"), width=24),
            Col("Նմուշ", "datastore.products → լիմիտ (500/100)", g("sample"), width=9)]


def cols_docs(s: Sources) -> list[Col]:
    R = "niche_requirements_*.json"
    return [Col("id", R + " → id", lambda r: r.sid, width=8), Col("Նիշա", R + " → subject", lambda r: r.m.get("subject") or r.rq.get("subject"), width=34),
            Col("Կատեգորիա", R + " → root", lambda r: _d(r.rq.get("root")), width=24), Col("Ինչ է պետք (փաստաթղթեր)", R + " → docs", lambda r: _d(r.rq.get("docs")), width=50),
            Col("ЧЗ", R + " → chz", lambda r: _d(r.rq.get("chz")), width=9), Col("Դրոշակներ", R + " → flags", lambda r: _d(r.rq.get("flags")), width=34),
            Col("Վերդիկտ", R + " → verdict", lambda r: _d(r.rq.get("verdict")), width=56), Col("Թույլատրվածություն", R + " → flags (մագնիս = արգելված)", lambda r: r.permitted(), width=22),
            Col("Պատճառ", R + " → why", lambda r: _d(r.rq.get("why")), width=40)]


def cols_seg(s: Sources) -> list[Col]:
    S_ = "screen_white_*_all.json"
    return [Col("id", S_ + " → id", lambda x: x["id"], width=8), Col("Նիշա", S_ + " → subj", lambda x: x.get("subj"), width=30),
            Col("Շերտ ₽", S_ + " → band", lambda x: x["band"], width=11), Col("Կարգավիճակ", "src.score.assess(սեգմենտ)", lambda x: s.assess(x)[0], width=14),
            Col("Վստահելիություն", "src.score.assess(սեգմենտ)", lambda x: s.assess(x)[1], width=10), Col("Քարտեր", S_ + " → cards", lambda x: x["cards"], "0", 8),
            Col("Վաճառք հատ/ամիս", S_ + " → sales", lambda x: x["sales"], "#,##0", 11), Col("Նորեկներ", S_ + " → new", lambda x: x["new"], "0", 9),
            Col("Նորեկի P25", S_ + " → new_q", lambda x: x["new_q"], "0", 9), Col("Նորեկի P50", S_ + " → new_p50", lambda x: x["new_p50"], "0", 9),
            Col("Top-1 %", S_ + " → top1", lambda x: x["top1"], "0", 8), Col("Top-6 %", S_ + " → top6", lambda x: x["top6"], "0", 8),
            Col("Վաճառողներ", S_ + " → sellers", lambda x: x["sellers"], "0", 10), Col("Գին (գնորդի) ₽", S_ + " → buyer", lambda x: x["buyer"], "#,##0", 11),
            Col("Վաճառողի գին ₽ (СПП ≤ 18)", S_ + " → seller", lambda x: x["seller"], "#,##0", 12), Col("Կոմիսիա %", S_ + " → com", lambda x: x["com"], "0", 9),
            Col("Buyout %", S_ + " → buyout", lambda x: x["buyout"], "0", 9), Col("Ծավալ լ", S_ + " → vol (գնահատական՝ " + "vol_assumed)", lambda x: x["vol"], "0.00", 9),
            Col("Ծավալը գնահատական", S_ + " → vol_assumed", lambda x: "այո" if x.get("vol_assumed") else "ոչ", width=11),
            Col("Մարժա % (СПП ≤ 18)", S_ + " → margin15", lambda x: x["margin15"], "0.0", 11), Col("Մարժա % (СПП 0)", S_ + " → margin_spp0", lambda x: x["margin_spp0"], "0.0", 11),
            Col("¥ գնահատական (11 %)", S_ + " → yest; yuan_unreliable", lambda x: x["yest"], "0.0", 11),
            Col("¥ գնահատականը անվստահելի", S_ + " → yuan_unreliable", lambda x: "այո" if x.get("yuan_unreliable") else "ոչ", width=12),
            Col("₽/ամիս (գնահատական)", S_ + " → month_est / month_est_winter", lambda x: x["month_est_winter"] if x.get("month_est_winter") is not None else x["month_est"], "#,##0", 13),
            Col("Ձմռան գործակից", S_ + " → winter", lambda x: _d(x.get("winter")), "0.00", 10)]


def cols_dossier(s: Sources) -> list[Col]:
    D = "dossier_<ниша>_<дата>.json"
    g = lambda *k: lambda d: _d(_dig(d, k))                                                   # noqa: E731
    return [Col("id", D + " → sid", g("sid"), width=8), Col("Նիշա", D + " → subject", g("subject"), width=30), Col("Որոշում", D + " → decision (src.decision)", g("decision"), width=12),
            Col("Վստահելիություն", D + " → grade", g("grade"), width=10), Col("Սպասվող ₽/ամիս", D + " → month_est", g("month_est"), "#,##0", 12),
            Col("Չափանիշ ₽/ամիս", D + " → bench_month (նույն հաշվարկ)", g("bench_month"), "#,##0", 12), Col("Մարժա % СПП 18", D + " → margin_spp18", g("margin_spp18"), "0.0", 11),
            Col("Վնասի ռիսկ % (Monte-Carlo)", D + " → loss_pct", g("loss_pct"), "0.0", 12), Col("¥", D + " → yuan", g("yuan"), "0.0", 8), Col("¥ աղբյուր", D + " → yuan_src", g("yuan_src"), width=18),
            Col("Եզակիություն", D + " → uniqueness", g("uniqueness"), width=12), Col("Փաստաթղթեր", D + " → docs", g("docs"), width=14), Col("Արգելափակում", D + " → blocked_by",
                                                                                                                                      lambda d: ", ".join(d.get("blocked_by") or []) or DASH, width=22),
            Col("Դարպասներ", D + " → gates.*.status", lambda d: "; ".join(f"{k} {v.get('status')}" for k, v in (d.get("gates") or {}).items()) or DASH, width=60),
            Col("Skeptic-ի վերդիկտ", "reports/analyst/skeptic_<ниша>_*.md → տող «Вердикт»", lambda d: s.skeptic.get(int(d["sid"]), DASH), width=60)]


def _dig(d, keys):
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d


# ───────────────────────────────── запись книги ─────────────────────────────────
def _styles():
    from openpyxl.styles import Alignment, Font, PatternFill
    return (Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E78"), Alignment(wrap_text=True, vertical="top"),
            lambda c: PatternFill("solid", fgColor=c))


def _banner(ws, s: Sources, title: str) -> None:
    from openpyxl.styles import Font, PatternFill
    age = f"{s.age_days} օր" if s.age_days is not None else "—"
    ws["A1"] = f"WB · {title} · data_month {s.month} · տվյալների տարիք {age} · {s.gate[1]}"
    ws["A1"].font = Font(bold=True, size=12)
    prelim = (not s.gate[0]) or (s.age_days is not None and s.age_days > 30)
    if prelim:
        why = [] if s.gate[0] else [f"ստուգված է {s.coverage['N']}-ը {s.coverage['M']}-ից"]
        if s.age_days is not None and s.age_days > 30:
            why.append(f"տվյալները {s.age_days} օրվա հին են")
        ws["A2"] = "ՆԱԽՆԱԿԱՆ, ՈՉ ԱՌԱՋԱՐԿ. " + "; ".join(why)
        ws["A2"].font = Font(bold=True, color="FFFFFF")
        ws["A2"].fill = PatternFill("solid", fgColor="C00000")


def _table(ws, cols: list[Col], objs: list, status_col: str | None = None, widths: bool = True) -> None:
    font, fill, wrap, mk = _styles()
    for j, c in enumerate(cols, 1):
        cell = ws.cell(HEADER_ROW, j, c.header)
        cell.font, cell.fill, cell.alignment = font, fill, wrap
        if widths:
            ws.column_dimensions[ws.cell(HEADER_ROW, j).column_letter].width = c.width
    sj = next((j for j, c in enumerate(cols, 1) if c.header == status_col), None) if status_col else None
    for i, o in enumerate(objs, HEADER_ROW + 1):
        for j, c in enumerate(cols, 1):
            v = c.get(o)
            cell = ws.cell(i, j, DASH if v is None else v)
            if c.fmt and not isinstance(cell.value, str):
                cell.number_format = c.fmt
        if sj:
            f = STATUS_FILL.get(str(ws.cell(i, sj).value))
            if f:
                ws.cell(i, sj).fill = mk(f)
    ws.row_dimensions[HEADER_ROW].height = 48
    ws.freeze_panes = ws.cell(HEADER_ROW + 1, 3)
    ws.auto_filter.ref = f"A{HEADER_ROW}:{ws.cell(HEADER_ROW + max(len(objs), 1), len(cols)).coordinate}"


def build_workbook(s: Sources):
    from openpyxl import Workbook
    from openpyxl.formatting.rule import ColorScaleRule
    wb = Workbook()
    rows = [Row(s, int(m["id"])) for m in s.universe]
    # 1
    ws1 = wb.active
    ws1.title = S1
    c1 = cols_main(s)
    _banner(ws1, s, "բոլոր նիշաները")
    _table(ws1, c1, rows, status_col="Կարգավիճակ")
    sc = next(j for j, c in enumerate(c1, 1) if c.header == "Գնահատական")
    L = ws1.cell(HEADER_ROW + 1, sc).column_letter
    ws1.conditional_formatting.add(f"{L}{HEADER_ROW + 1}:{L}{HEADER_ROW + len(rows)}",
                                   ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="63BE7B"))
    # 2
    ws2 = wb.create_sheet(S2)
    c2 = cols_season(s)
    _banner(ws2, s, "սեզոնայնություն և վաճառքներ ըստ ամիսների (հատ/ամիս)")
    _table(ws2, c2, rows, status_col="Կարգավիճակ")
    first = 4 + 13 + 4 + 1
    a, b = ws2.cell(HEADER_ROW + 1, first), ws2.cell(HEADER_ROW + len(rows), first + 12)
    ws2.conditional_formatting.add(f"{a.coordinate}:{b.coordinate}", ColorScaleRule(
        start_type="min", start_color="5B9BD5", mid_type="num", mid_value=100, mid_color="FFFFFF", end_type="max", end_color="F8696B"))
    # 3
    ws3 = wb.create_sheet(S3)
    segs = [x for m in s.universe for x in sorted(s.segs.get(int(m["id"]), []), key=lambda z: int(z["band"].split("-")[0]))]
    _banner(ws3, s, "գնային շերտեր (սեգմենտներ)")
    _table(ws3, cols_seg(s), segs, status_col="Կարգավիճակ")
    # 4, 5
    ws4 = wb.create_sheet(S4)
    _banner(ws4, s, "մենաշնորհ (top-500, վաճառողների անուններ չկան)")
    _table(ws4, cols_mono(s), rows)
    ws5 = wb.create_sheet(S5)
    _banner(ws5, s, "փաստաթղթեր (դեկլարացիա / отказное / ЧЗ)")
    _table(ws5, cols_docs(s), rows)
    # 6
    ws6 = wb.create_sheet(S6)
    _banner(ws6, s, "dossier-ներ (խորացված վերլուծություն)")
    _table(ws6, cols_dossier(s), sorted(s.dossiers, key=lambda d: int(d["sid"])), status_col=None)
    # 0 — после остальных (нужны размеры), но ставим первым
    ws0 = wb.create_sheet(S0, 0)
    _summary(ws0, s, rows)
    # 7
    ws7 = wb.create_sheet(S7)
    _sources(ws7, s, [(S1, c1), (S2, cols_season(s)), (S3, cols_seg(s)), (S4, cols_mono(s)), (S5, cols_docs(s)), (S6, cols_dossier(s))])
    return wb


def _summary(ws, s: Sources, rows: list[Row]) -> None:
    from openpyxl.styles import Font, PatternFill
    _banner(ws, s, "ամփոփում")
    cnt = collections.Counter((r.p.get("status") or "НЕТ ДАННЫХ") for r in rows)
    st = s.coverage
    kv = [("Ստուգված նիշաներ (N / M)", f"{st['N']} / {st['M']} ({st['pct']} %)"), ("Տվյալների ամիս (data_month)", s.month),
          ("Տվյալների տարիք", f"{s.age_days} օր" if s.age_days is not None else DASH), ("Ծածկույթի դարպաս", s.gate[1]),
          ("Ներկայիս որոշում (src.decision)", f"{s.decision.get('decision')} — {s.decision.get('product')}"),
          ("Ֆայլը ստեղծվել է", s.today.isoformat()), ("Թվերի աղբյուրը", "միայն նախագծի ֆայլեր (0 հարցում). տե՛ս թերթ 7"),
          ("Մոդելի կանոններ", "ՍՊՊ ≤ 18 %, ДРР 15 %, նորեկի P25, ձմռան գործակից ≤ 1,5. config/project.yaml → pool")]
    r0 = HEADER_ROW
    for i, (k, v) in enumerate(kv):
        ws.cell(r0 + i, 1, k).font = Font(bold=True)
        ws.cell(r0 + i, 2, v)
    r = r0 + len(kv) + 2
    ws.cell(r, 1, "Կարգավիճակ").font = Font(bold=True)
    ws.cell(r, 2, "Նիշաների քանակ").font = Font(bold=True)
    ws.cell(r, 3, "Նշանակություն").font = Font(bold=True)
    for i, (k, v) in enumerate(sorted(cnt.items(), key=lambda x: -x[1]), r + 1):
        c = ws.cell(i, 1, k)
        if k in STATUS_FILL:
            c.fill = PatternFill("solid", fgColor=STATUS_FILL[k])
        ws.cell(i, 2, v)
        ws.cell(i, 3, STATUS_HELP.get(k, ""))
    r = r + len(cnt) + 3
    if s.gate[0]:
        ws.cell(r, 1, "Լավագույն 20-ը (ըստ գնահատականի)").font = Font(bold=True)
        top = sorted((x for x in rows if x.p.get("status") == "КАНДИДАТ"), key=lambda x: -(x.p.get("score") or 0))[:20]
        for i, x in enumerate(top, r + 1):
            ws.cell(i, 1, x.sid)
            ws.cell(i, 2, x.m.get("subject"))
            ws.cell(i, 3, x.p.get("score"))
    else:
        c = ws.cell(r, 1, "Լավագույնների ցանկ չկա. ծածկույթը 100 % չէ (CLAUDE.md. ոչ մի նիշա չենք առաջարկում մինչև բոլորը ստուգված լինեն)։")
        c.font = Font(bold=True, color="C00000")
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 60
    ws.column_dimensions["C"].width = 90


def _sources(ws, s: Sources, specs: list[tuple[str, list[Col]]]) -> None:
    from openpyxl.styles import Font
    _banner(ws, s, "աղբյուրներ և բառարան")
    r = HEADER_ROW
    for j, h in enumerate(("Թերթ", "Սյունակ", "Ծագում (ֆայլ → դաշտ / բանաձև)", f"Ժամանակահատված"), 1):
        ws.cell(r, j, h).font = Font(bold=True)
    for sheet, cols in specs:
        for c in cols:
            r += 1
            ws.cell(r, 1, sheet)
            ws.cell(r, 2, c.header)
            ws.cell(r, 3, c.src)
            ws.cell(r, 4, "13 ամիս մինչև " + s.month if "monthly" in c.src or c.header.startswith(("20", "Ինդեք")) else s.month)
    r += 2
    ws.cell(r, 1, "Կարգավիճակների նշանակություն").font = Font(bold=True)
    for k, v in STATUS_HELP.items():
        r += 1
        ws.cell(r, 1, k)
        ws.cell(r, 2, v)
    r += 2
    ws.cell(r, 1, "Վստահելիություն A–D").font = Font(bold=True)
    for k, v in GRADE_HELP.items():
        r += 1
        ws.cell(r, 1, k)
        ws.cell(r, 2, v)
    r += 2
    ws.cell(r, 1, "Կանոններ").font = Font(bold=True)
    for t in ("«—» = տվյալը չկա, պատճառը «Բացակա տվյալներ» / «Ինչու» սյունակներում. երբեք 0։",
              "Եթե niche_pool-ում դաշտը չկա (ОТСЕЯНО), վերցվում է նույն գնային շերտի screen_white տողից (թերթ 3)։", "Վաճառողների անուններ չկան (միայն մասնաբաժիններ)։",
              "Ամսական թվերը Saleflow-ի գնահատականներ են (ոչ վաճառողի իրական հաշվետվություն)։", "«Ինդեքս» = ամսվա վաճառք / ամսական միջին × 100. տարբեր նիշաները համեմատելի են։"):
        r += 1
        ws.cell(r, 1, t)
    for col, w in zip("ABCD", (18, 40, 80, 24)):
        ws.column_dimensions[col].width = w


# ───────────────────────────────── вывод и Drive ─────────────────────────────────
def build(out: str | None = None, drive: bool = True, s: Sources | None = None) -> dict:
    from src.project_cfg import get as P
    s = s or load_sources()
    wb = build_workbook(s)
    out_path = Path(out) if out else ROOT / "reports" / f"WB_{s.month}_{s.today}.xlsx"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    res = {"file": str(out_path), "niches": len(s.universe), "coverage": s.gate[1], "drive": None, "drive_note": ""}
    if drive:
        res["drive"], res["drive_note"] = copy_to_drive(out_path, P("excel.drive_dir"), P("excel.file_name") or "wb.xlsx")
    return res


def copy_to_drive(src: Path, drive_dir: str | None, name: str) -> tuple[str | None, str]:
    """Копия в синхронизируемую папку Google Drive for Desktop (она сама загрузит файл). Нет папки — не ошибка: файл остаётся в reports/."""
    if not drive_dir:
        return None, "excel.drive_dir не задан в config/project.yaml"
    d = Path(drive_dir)
    if not d.parent.exists():
        return None, (f"папка Google Drive не найдена ({drive_dir}): установите Google Drive for Desktop и укажите путь в "
                      "config/project.yaml → excel.drive_dir; файл остаётся в reports/")
    d.mkdir(parents=True, exist_ok=True)
    dst = d / name
    shutil.copyfile(src, dst)
    return str(dst), "скопировано в синхронизируемую папку Google Drive (загрузка — автоматически)"


# ───────────────────────────────── проверка ─────────────────────────────────
def _col_map(ws) -> dict[str, int]:
    return {str(ws.cell(HEADER_ROW, j).value): j for j in range(1, ws.max_column + 1) if ws.cell(HEADER_ROW, j).value}


def _raw_monthly(sid: int, months: list[str]) -> list[float | None]:
    """Независимо от score.monthly: читаем сырой файл ряда напрямую."""
    cands = sorted(ROOT.glob(f"data/raw/saleflow/trends/*/{sid}.json")) + [ROOT / f"data/raw/saleflow/niche_deep/trends_{sid}.json"]
    cands = [c for c in cands if c.exists()]
    if not cands:
        return [None] * len(months)
    d = _jload(str(max(cands, key=lambda c: c.stat().st_mtime)))
    by: dict[str, float] = {}
    for r in (d.get("data") if isinstance(d, dict) else d) or []:
        by[(r.get("label_date") or "")[:7]] = by.get((r.get("label_date") or "")[:7], 0) + (r.get("sales") or 0)
    return [by.get(m) or None for m in months]


def _raw_mono(sid: int, month: str, cfg: dict) -> dict | None:
    from src.datastore import product_dirs
    for d in product_dirs(month):
        p = ROOT / d / f"{sid}.json"
        if p.exists():
            x = _jload(str(p))
            return monopoly_stats(x.get("data") if isinstance(x, dict) else x, cfg)
    return None


def check(path: str | None = None, n: int | None = None, seed: int = 1, s: Sources | None = None) -> list[str]:
    """Пересчёт из СЫРЫХ файлов по случайным нишам: статус, оценка, 13 месячных значений, доли продавцов, документы. → список расхождений."""
    from openpyxl import load_workbook
    from src.project_cfg import get as P
    s = s or load_sources()
    path = path or (sorted(glob.glob(str(ROOT / "reports/WB_*.xlsx"))) or [None])[-1]
    if not path:
        return ["нет файла reports/WB_*.xlsx — сначала python -m src.excel_report"]
    wb = load_workbook(path, data_only=True)
    bad: list[str] = []
    ws1, ws2, ws4, ws5 = wb[S1], wb[S2], wb[S4], wb[S5]
    cm1, cm2, cm4, cm5 = _col_map(ws1), _col_map(ws2), _col_map(ws4), _col_map(ws5)
    ids = [int(ws1.cell(i, 1).value) for i in range(HEADER_ROW + 1, ws1.max_row + 1) if ws1.cell(i, 1).value not in (None, "")]
    if len(ids) != len(s.universe):
        bad.append(f"строк на листе 1: {len(ids)}, ниш в M: {len(s.universe)}")
    if len(set(ids)) != len(ids):
        bad.append("на листе 1 есть дубликаты id")
    row_of = {sid: HEADER_ROW + 1 + k for k, sid in enumerate(ids)}
    for sid, i in row_of.items():
        if ws1.cell(i, cm1["Կարգավիճակ"]).value in (None, "", DASH):
            bad.append(f"{sid}: пустой статус")
    pool = {int(p["id"]): p for p in _jload(_latest("data/processed/niche_pool_2*.json"))}
    req_f = _latest("data/processed/niche_requirements_2[0-9][0-9][0-9]-*.json")
    req = {int(r["id"]): r for r in _jload(req_f)} if req_f else {}
    months = s.months
    k = n if n is not None else (P("excel.check_sample") or 30)
    sample = random.Random(seed).sample(ids, min(k, len(ids)))
    sample += [x for x in (437, 1142) if x in row_of and x not in sample]

    def eq(a, b) -> bool:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b) < 1e-6
        return a == b

    for sid in sample:
        i1 = row_of[sid]
        p = pool.get(sid) or {}
        exp = p.get("status") or DASH
        if ws1.cell(i1, cm1["Կարգավիճակ"]).value != exp:
            bad.append(f"{sid}: статус {ws1.cell(i1, cm1['Կարգավիճակ']).value!r} ≠ {exp!r} (niche_pool)")
        scored = p.get("status") not in (None, "ОТСЕЯНО", "НЕТ СЕГМЕНТА", "НЕТ ДАННЫХ") and p.get("grade") in ("A", "B", "C")
        exp_score = p.get("score") if scored else DASH
        if not eq(ws1.cell(i1, cm1["Գնահատական"]).value, exp_score):
            bad.append(f"{sid}: оценка {ws1.cell(i1, cm1['Գնահատական']).value!r} ≠ {exp_score!r} (niche_pool)")
        raw = _raw_monthly(sid, months)
        i2 = HEADER_ROW + 1 + ids.index(sid)
        for m, v in zip(months, raw):
            cell = ws2.cell(i2, cm2[m]).value
            if not eq(cell, v if v else DASH):
                bad.append(f"{sid}: продажи {m}: в файле {cell!r}, в сыром ряду {v!r}")
        mono = _raw_mono(sid, s.month, s.cfg)
        for key, h in (("top1", "Top-1 %"), ("top3", "Top-3 %"), ("top6", "Top-6 %"), ("label", "Պիտակ"), ("sellers", "Վաճառողներ")):
            cell = ws4.cell(i2, cm4[h]).value
            if not eq(cell, (mono or {}).get(key, DASH)):
                bad.append(f"{sid}: монополия {h}: в файле {cell!r}, из сырых карточек {(mono or {}).get(key, DASH)!r}")
        rq = req.get(sid) or {}
        for key, h in (("docs", "Ինչ է պետք (փաստաթղթեր)"), ("chz", "ЧЗ")):
            cell = ws5.cell(i2, cm5[h]).value
            if not eq(cell, rq.get(key) or DASH):
                bad.append(f"{sid}: документы {h}: в файле {cell!r}, в справочнике {rq.get(key)!r}")
    if not bad and ws1.cell(1, 1).value is None:
        bad.append("нет шапки (data_month / покрытие)")
    return bad


# ───────────────────────────────── запросы к файлу ─────────────────────────────────
def query(expr: str, path: str | None = None, limit: int = 50) -> list[dict]:
    """«Заголовок=значение;Заголовок>=число;Заголовок~подстрока;Заголовок!=значение» по листу 1 последнего файла."""
    from openpyxl import load_workbook
    path = path or (sorted(glob.glob(str(ROOT / "reports/WB_*.xlsx"))) or [None])[-1]
    if not path:
        return []
    ws = load_workbook(path, data_only=True)[S1]
    cm = _col_map(ws)
    conds = []
    for part in [x.strip() for x in expr.split(";") if x.strip()]:
        for op in (">=", "<=", "!=", "=", "~", ">", "<"):
            if op in part:
                h, v = part.split(op, 1)
                if h.strip() not in cm:
                    raise SystemExit(f"нет колонки {h.strip()!r}; python -m src.excel_report --columns")
                conds.append((cm[h.strip()], op, v.strip()))
                break
    out = []
    for i in range(HEADER_ROW + 1, ws.max_row + 1):
        ok = True
        for j, op, v in conds:
            cell = ws.cell(i, j).value
            try:
                a, b = float(cell), float(v)
            except (TypeError, ValueError):
                a, b = str(cell), v
            ok &= {"=": a == b, "!=": a != b, "~": v.lower() in str(cell).lower(), ">=": isinstance(a, float) and a >= b,
                   "<=": isinstance(a, float) and a <= b, ">": isinstance(a, float) and a > b, "<": isinstance(a, float) and a < b}[op]
        if ok:
            out.append({h: ws.cell(i, j).value for h, j in cm.items()})
            if len(out) >= limit:
                break
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", nargs="?", const="", help="проверить файл (по умолчанию последний reports/WB_*.xlsx)")
    ap.add_argument("--query")
    ap.add_argument("--columns", action="store_true")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--out")
    ap.add_argument("--no-drive", action="store_true")
    a = ap.parse_args()
    if a.columns:
        from openpyxl import load_workbook
        f = (sorted(glob.glob(str(ROOT / "reports/WB_*.xlsx"))) or [None])[-1]
        print("\n".join(_col_map(load_workbook(f, data_only=True)[S1])) if f else "нет файла")
        return 0
    if a.query:
        rows = query(a.query, limit=a.limit)
        print(f"найдено строк: {len(rows)}")
        for r in rows:
            print(f"  {r.get('id')} {r.get('Նիշա')} | {r.get('Կարգավիճակ')} | {r.get('Վստահելիություն A–D')} | ₽/ամիս {r.get('₽/ամիս (գնահատական)')} | ЧЗ {r.get('ЧЗ')} | պիկ {r.get('Գագաթնակետի ամիս')}")
        return 0
    if a.check is not None:
        bad = check(a.check or None)
        print("ПРОВЕРКА: OK — расхождений нет" if not bad else f"ПРОВЕРКА: {len(bad)} расхождений")
        for b in bad[:40]:
            print("  ✗", b)
        return 1 if bad else 0
    r = build(a.out, drive=not a.no_drive)
    print(f"готово: {r['file']} — {r['niches']} ниш. {r['coverage']}")
    print(f"Google Drive: {r['drive'] or '—'} ({r['drive_note'] or 'пропущено'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

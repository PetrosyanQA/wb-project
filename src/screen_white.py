"""Скрин ценовых сегментов под белый ввоз (исправленная модель 2026-10-27). 0 запросов.

    python -m src.screen_white                    # все сегменты → data/processed/screen_white_<дата>.json + топ в консоль
    python -m src.screen_white --top 40 --batch 400 --china-pct 11

Сегмент = предмет × ценовая полоса (топ-500 Saleflow 07.2026, очищенный clean_items).
Цена продавца = медиана цены покупателя / (1 − СПП FBS Evirma); комиссия FBS AM — WB API; выкуп — медиана поля purchase
карточек сегмента (≥ 5 карточек), иначе по нише, иначе 80 % [допущение] — до 2026-10-27 стояло 80 % по умолчанию (ошибка: сумки 51–55 %).
Себестоимость белого ввоза = 1,446 × ¥ × 13,29 + $1,5/кг + 15 800 ₽ / партия (КП YUAN EXIM 22.10.2026).
Цикл 26.11 (аудит R5/R7/R8/R10): цена продавца — при СПП ≤ pool.econ_spp_cap (18 %, наш кабинет не измерен), ДРР = pool.econ_drr
(15 %, старт новичка), продажи новичка — квантиль pool.newcomer_quantile (P25: в топ-500 видны только выжившие), зима ≤ pool.winter_cap.
¥max — потолок цены в Китае, при котором маржа ≥ 18 % и ROI ≥ 60 % при этом ДРР.
¥ оценка = china_pct % от цены покупателя [допущение: по 1688 для 7 ниш ¥ = 8–19 % цены WB, медиана ≈ 11 %]; для электроники и техники
(pool.unreliable_yuan_words) оценка врёт (геймпады ¥48, принтеры ¥249) → yuan_unreliable: без реального ¥ сегмент не КАНДИДАТ.
Прибыль/мес (month_est) = прибыль/шт × продажи новичка P25 × зимний коэффициент (если известен); margin_spp0 — маржа при СПП 0 %.
Фильтр: зимний спрос ≥ 60 % июля (сезон известен для 241 ниши), первая партия ≥ 80 шт на 100 000 ₽.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import json
import os
import statistics as st
import sys

from src.outliers import clean_items
from src.project_cfg import get as P
from src.unit_econ import load_scheme, unit_economics

sys.stdout.reconfigure(encoding="utf-8")
CFG = load_scheme("am_fbs")
BANDS = [(500, 800), (800, 1000), (1000, 1500), (1500, 2000), (2000, 2600), (2600, 3500), (3500, 5000), (5000, 7000), (7000, 10000)]
from src.white_import import CNY, CUSTOMS, K, USD, landed  # noqa: E402,F401 — landed() реэкспорт для старых импортов — параметры белого ввоза в config/landed_cost.yaml


def jl(p):
    return json.load(open(p, encoding="utf-8"))


from src.evirma import latest_snapshot  # noqa: E402
EV_DATE, EV = latest_snapshot()      # СПП Evirma: самый свежий снимок data/raw/evirma/<дата>/ranges.json (раньше — временная папка арены)
from src.commission import all_fbs  # noqa: E402
COM = all_fbs()                     # комиссия FBS AM-кабинета: самый свежий дамп WB API (src/commission.py)
REQ = {r["id"]: r for r in jl(sorted(glob.glob("data/processed/niche_requirements_2[0-9][0-9][0-9]-*.json"))[-1])}   # самый свежий справочник
NC = {r["id"]: r for r in jl("data/processed/niche_nocargo_2026-10-22.json")}
SEASON = {r["id"]: r["index"] for r in jl("data/processed/all_niches_season_2026-10-11.json")}   # индекс спроса по месяцам, 241 ниша
BUDGET_GOODS = 100_000   # ₽ на первую партию из $2 000 (остальное — реклама и резерв) [допущение]


def last_winter(month: str) -> list[str]:
    """Последние декабрь, январь, февраль не позже month (зима, ближайшая к месяцу данных)."""
    from src.score import months_back
    back = months_back(month, 12)
    return [next(m for m in back if m.endswith(f"-{mm}")) for mm in ("12", "01", "02")]


def winter_factor(sid, month=None):
    """Спрос дек–фев к МЕСЯЦУ ДАННЫХ (data_month), а не к июлю: продажи выборки — за data_month (аудит 26.11:
    при data_month = октябрь коэффициент «к июлю» искажал оценку). Сначала помесячный ряд ниши (src.score.monthly:
    trends/<месяц>/ и niche_deep), иначе индекс сезона 241 ниши. None = сезон неизвестен."""
    from src.score import monthly
    month = month or str(P("data_month"))
    by = monthly(sid)
    base = (by.get(month) or {}).get("sales")
    w = [(by.get(m) or {}).get("sales") for m in last_winter(month)]
    if base and all(w):
        return round(sum(w) / 3 / base, 2)
    ix = SEASON.get(sid)
    mm = month[5:7]
    if ix and ix.get(mm) and all(ix.get(x) for x in ("12", "01", "02")):
        return round((ix["12"] + ix["01"] + ix["02"]) / 3 / ix[mm], 2)
    return None


def spp_fbs(sid, seller):
    for x in EV.get(str(sid), {}).get("fbs") or []:
        if seller >= (x["price_from"] or 0) and (x["price_to"] is None or seller < x["price_to"]):
            return x["spp"]
    return None


VOL_ASSUMED = 2.0   # л, если у сегмента < 3 карточек с габаритами


def seller_for(sid, buyer):
    s = s2 = buyer
    for _ in range(30):
        p = spp_fbs(sid, s)
        if p is None:
            return None, None
        s2 = buyer / (1 - p / 100)
        if abs(s2 - s) < 1:
            break
        s = s2
    return round(s2), spp_fbs(sid, s2)


def econ(seller, yuan, vol, kg, com, buyout, drr, batch, buyer=None):
    return unit_economics(seller, landed(yuan, kg, batch), vol, CFG, with_breakeven=False, buyout_pct=buyout, buyer_price=buyer,
                          ad_share_of_revenue_pct=drr, commission_pct=com, tax_rate_pct=10)


def max_yuan(seller, vol, kg, com, buyout, batch, drr=None):
    drr = P("pool.econ_drr") if drr is None else drr
    T = CFG["targets"]                  # пороги из config/unit_economics.yaml (было 18 / 60 в коде)
    ok = lambda y: (lambda e: e["net_margin_pct"] >= T["min_net_margin_pct"] and e["roi_on_goods_pct"] >= T["min_roi_on_cost_pct"])(econ(seller, y, vol, kg, com, buyout, drr, batch))
    if not ok(0):
        return 0.0
    lo, hi = 0.0, seller / CNY
    for _ in range(40):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if ok(m) else (lo, m)
    return round(lo, 1)


def load(sid):
    """Карточки ниши за июль 2026 (надёжный месяц) — src/datastore.products()."""
    from src.datastore import products
    rows, _ = products(sid, month=P("data_month"))
    return rows


def quantile(xs, q):
    """Квантиль по отсортированному списку (P25 = q 0.25); пусто → 0."""
    return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else 0


def yuan_unreliable(subj, flags) -> bool:
    s = f"{subj or ''} {flags or ''}".lower()
    return any(w in s for w in P("pool.unreliable_yuan_words"))


def run(ids, batch, china_pct):
    out = []
    drr, cap, q = P("pool.econ_drr"), P("pool.econ_spp_cap"), P("pool.newcomer_quantile")
    for sid in ids:
        rows = load(sid)
        if not rows:
            continue
        for r in rows:
            r["price"] = r.get("final_price_average") or r.get("final_price")
        kept, rep = clean_items(rows, {"outliers": {"price_upper_ratio": 15, "price_lower_ratio": 0.05}}, expected_subject=sid)
        com = COM.get(sid)
        buyout_niche = (NC.get(sid) or {}).get("buyout_real") or (NC.get(sid) or {}).get("buyout") or 80   # запасной; 80 — допущение
        for lo, hi in BANDS:
            seg = [r for r in kept if lo <= (r["price"] or 0) < hi and (r.get("sales") or 0) > 0]
            if len(seg) < 5:
                continue
            sales = sum(r["sales"] for r in seg)
            newp = sorted(r["sales"] for r in seg if P("newcomer_from") <= (r.get("sku_first_date") or "") <= P("newcomer_to"))
            bysel = collections.Counter()
            for r in seg:
                bysel[r.get("seller")] += r["sales"]
            vols = [r["package_length"] * r["package_width"] * r["package_height"] / 1000 for r in seg
                    if r.get("package_length") and r.get("package_width") and r.get("package_height")]
            buyer = st.median(r["price"] for r in seg)
            seller_comp, spp = seller_for(sid, buyer)                          # как ставят цену конкуренты (их СПП, Evirma)
            if seller_comp is None or com is None:
                continue
            spp_used = min(spp, cap)                                              # [R7] наша СПП не измерена → не выше 18 %
            seller = round(buyer / (1 - spp_used / 100))
            vol_assumed = len(vols) < 3                                        # в новых выгрузках Saleflow габаритов часто нет
            vol = st.median(vols) if not vol_assumed else VOL_ASSUMED          # [допущение] → проверить по карточкам WB (wb_cdn_card)
            pur = [r["purchase"] for r in seg if r.get("purchase")]                # реальный выкуп карточек сегмента (Saleflow)
            buyout = st.median(pur) if len(pur) >= 5 else buyout_niche
            kg = (NC.get(sid) or {}).get("kg") or max(0.1, 0.22 * vol)
            ymax = max_yuan(seller, vol, kg, com, buyout, batch)
            yest = buyer * china_pct / 100 / CNY
            e = econ(seller, yest, vol, kg, com, buyout, drr, batch, buyer)
            e0 = econ(buyer, yest, vol, kg, com, buyout, drr, batch, buyer)      # СПП 0 %: цена продавца = цена покупателя
            p50 = st.median(newp) if newp else 0
            pq = quantile(newp, q)
            wf = winter_factor(sid)
            wfc = min(wf, P("pool.winter_cap")) if wf else None
            unit_cost = landed(yest, kg, batch)
            out.append(dict(id=sid, subj=REQ.get(sid, {}).get("subject"), band=f"{lo}-{hi}", cards=len(seg), sales=sales,
                            new=len(newp), new_p25=quantile(newp, 0.25), new_p50=p50, new_q=pq,
                            top1=round(bysel.most_common(1)[0][1] / sales * 100), top6=round(sum(v for _, v in bysel.most_common(6)) / sales * 100), sellers=len(bysel), vol=round(vol, 2),
                            buyer=round(buyer), seller=seller, seller_comp=seller_comp, spp=spp, spp_used=spp_used, com=com, buyout=buyout,
                            ymax=ymax, ymax_pct=round(ymax * CNY / buyer * 100, 1), yest=round(yest, 1),
                            profit=round(e["net_profit"]), margin15=e["net_margin_pct"], margin_spp0=e0["net_margin_pct"], drr=drr,
                            month_est=round(e["net_profit"] * pq), winter=wf,
                            month_est_winter=round(e["net_profit"] * pq * wfc) if wf else None,
                            yuan_unreliable=yuan_unreliable(REQ.get(sid, {}).get("subject"), REQ.get(sid, {}).get("flags")),
                            unit_cost=round(unit_cost), batch_units=int(BUDGET_GOODS // unit_cost), kg=kg, dropped=rep["dropped_pct"],
                            verdict=REQ.get(sid, {}).get("verdict", "")[:2], flags=REQ.get(sid, {}).get("flags"), vol_assumed=vol_assumed))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--batch", type=int, default=400)
    ap.add_argument("--china-pct", type=float, default=P("pool.china_pct"))
    ap.add_argument("--all", action="store_true",
                    help="все ниши, кроме одежды/обуви и магнитов (ЧЗ и документы — с пометкой); сезон неизвестен — не отсев, а «сезон ?»")
    a = ap.parse_args()
    from src.datastore import product_dirs                 # все папки выгрузок data_month (в т. ч. src.wb collect --full)
    ids = sorted({int(os.path.basename(p)[:-5]) for d in product_dirs(P("data_month")) for p in glob.glob(f"{d}/*.json")
                  if os.path.basename(p)[:-5].isdigit()})
    if a.all:                                       # [пользователь 02.11] запрет — только магниты; одежду и обувь не берём
        cloth = lambda root: any(w in (root or "").lower() for w in P("excluded_roots"))   # noqa: E731
        ok = [i for i in ids if i in REQ and not any(b in str(REQ[i].get("flags")).lower() for b in P("banned_words")) and not cloth(REQ[i].get("root"))]
    else:
        ok = [i for i in ids if i in REQ and REQ[i]["verdict"][:1] in ("🟢", "🟡")]
    res = run(ok, a.batch, a.china_pct)
    out = f"data/processed/screen_white_{dt.date.today()}{'_all' if a.all else ''}.json"
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False)
    season_ok = lambda r: (r["winter"] or 0) >= P("pool.winter_min") or (a.all and r["winter"] is None)   # noqa: E731
    good = [r for r in res if r["ymax_pct"] >= a.china_pct * P("pool.ymax_ratio") and r["new_q"] >= P("pool.new_p25_min")
            and r["top1"] <= P("pool.top1_max") and season_ok(r) and r["batch_units"] >= P("pool.batch_min_units")]
    good.sort(key=lambda r: -(r["month_est_winter"] if r["month_est_winter"] is not None else r["month_est"]))
    print(f"ниш {len(ok)}, сегментов {len(res)}; проходят (¥max ≥ {a.china_pct * 1.3:.0f} % цены, новичок P25 ≥ {P('pool.new_p25_min')}, топ-1 ≤ 35 %, "
          f"зимний спрос ≥ 60 % месяца данных{' или сезон неизвестен' if a.all else ''}, партия ≥ 80 шт на {BUDGET_GOODS} ₽): {len(good)} → {out}")
    for r in good[:a.top]:
        month = f"{r['month_est_winter']:>8} ₽/мес зимой" if r["month_est_winter"] is not None else f"{r['month_est']:>8} ₽/мес июль, сезон ?"
        print(f"{r['id']:>5} {str(r['subj'])[:26]:<26} {r['band']:>9} {r['buyer']:>5}₽ СПП{r['spp']:>3}→{r['spp_used']} ком{r['com']:>5} выкуп{r['buyout']:>3} "
              f"¥max{r['ymax']:>6} ({r['ymax_pct']:>4}%) маржа{r['drr']} {r['margin15']:>5}% СПП0 {r['margin_spp0']:>5}% "
              f"новичок P25 {r['new_q']:>5} топ1 {r['top1']:>2}% зима×{r['winter']} партия {r['batch_units']} шт → {month} {r['verdict']} {r['flags'] or ''}")


if __name__ == "__main__":
    main()

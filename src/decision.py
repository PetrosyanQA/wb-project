"""Единый объект решения по товару (аудит 2026-11-02): ворота → TEST / SOURCE / SCALE / WATCHLIST / HOLD / REJECT.

    python -m src.decision                  # текущий товар из config/decision_current.yaml
    python -m src.decision --json

Правила (решение не может обогнать доказательства):
  юридический FAIL или любой FAIL / уникальность REJECT → REJECT
  конкуренция FAIL (монополия сегмента, src/score.py)    → REJECT; ворота необязательные: нет → не блокирует
  UNKNOWN по спросу, уникальности, поставщику, экономике → HOLD
  экономика / поставщик ESTIMATE                         → WATCHLIST (можно запросить КП и образец, нельзя платить партию)
  уникальность SIGNAL_ONLY                               → WATCHLIST
  нет образца                                            → нельзя SOURCE (максимум «заказать образец»)
  нет вердикта skeptic = PASS («ПРОПУСКАЮ»)               → нельзя TEST / SCALE (партию не покупаем)
  нет тестовых продаж                                    → нельзя SCALE
  пробная партия (trial_batch_cost_rub) вне лимита       → нельзя TEST (config/limits.yaml)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import yaml

sys.stdout.reconfigure(encoding="utf-8")
CFG = Path(__file__).resolve().parents[1] / "config" / "decision_current.yaml"
CORE = ("external_demand", "wb_demand", "uniqueness", "supplier", "economics", "legal")


def load(path: Path = CFG) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def decide(c: dict) -> dict:
    g = {k: (v or {}).get("status", "UNKNOWN") for k, v in (c.get("gates") or {}).items()}
    s = lambda k: g.get(k, "UNKNOWN")                                          # noqa: E731
    blocked, nxt = [], ""
    if s("legal") == "FAIL" or s("uniqueness") == "REJECT" or any(s(k) == "FAIL" for k in CORE + ("competition",)):
        return _out(c, g, "REJECT", "HIGH", [k for k in CORE + ("competition",) if s(k) in ("FAIL", "REJECT")],
                    "товар закрываем, следующий из копилки")
    blocked = [k for k in CORE if s(k) in ("UNKNOWN", "HOLD")]
    if blocked:
        return _out(c, g, "HOLD", "LOW", blocked, f"добыть данные: {', '.join(blocked)}")
    est = [k for k in ("supplier", "economics") if s(k) == "ESTIMATE"]
    if est or s("uniqueness") == "SIGNAL_ONLY":
        blocked = est + (["uniqueness"] if s("uniqueness") == "SIGNAL_ONLY" else [])
        return _out(c, g, "WATCHLIST", "MEDIUM", blocked,
                    "получить КП с нужной комплектацией и заказать образец (партию не оплачивать)")
    if s("sample") != "PASS":
        return _out(c, g, "SOURCE", "MEDIUM", ["sample"], "заказать и проверить образец по жалобам")
    if s("skeptic") == "FAIL":     # вердикт БЛОКИРУЮ уже есть — повторно агента не запускать, а снять условия из evidence
        ev = ((c.get("gates") or {}).get("skeptic") or {}).get("evidence", "")
        return _out(c, g, "HOLD", "MEDIUM", ["skeptic"], f"skeptic БЛОКИРУЕТ партию; снять условия: {ev or 'см. gates.skeptic.evidence'}")
    if s("skeptic") != "PASS":     # образец XML-цепочки /pipeline: партию без вердикта «ПРОПУСКАЮ» от skeptic не покупаем
        return _out(c, g, "SOURCE", "MEDIUM", ["skeptic"],
                    "запустить агента skeptic (.claude/agents/skeptic.md): нужен вердикт ПРОПУСКАЮ до тестовой партии")
    if s("test_sales") != "PASS":
        ok, why = batch_check(c)
        if not ok:      # TEST означает «платим пробную партию» — она обязана влезать в лимит config/limits.yaml
            return _out(c, g, "SOURCE", "MEDIUM", ["trial_batch"], f"пробная партия не проходит лимит: {why}")
        return _out(c, g, "TEST", "MEDIUM", ["test_sales"], "тестовая партия 50–100 шт → живая карточка → 30 дней → kill_rules")
    return _out(c, g, "SCALE", "HIGH", [], "основная партия по config/launch.yaml")


def trial_batch_ok(batch_cost_rub: float, limits: dict | None = None) -> tuple[bool, str]:
    """Пробная партия ≤ trial_batch_max_share капитала (config/limits.yaml; правило примера setup_wb_project_v2, 25.11.2026)."""
    lim = limits if limits is not None else yaml.safe_load((CFG.parent / "limits.yaml").read_text(encoding="utf-8"))
    cap, share = lim.get("capital_rub"), lim.get("trial_batch_max_share", 0.20)
    if not cap:
        return False, "капитал не задан в config/limits.yaml"
    cap_batch = cap * share
    if batch_cost_rub > cap_batch:
        return False, f"партия {batch_cost_rub:,.0f} ₽ больше лимита {cap_batch:,.0f} ₽ ({share:.0%} капитала) — уменьшить".replace(",", " ")
    return True, f"партия {batch_cost_rub:,.0f} ₽ в лимите {cap_batch:,.0f} ₽ ({share:.0%} капитала)".replace(",", " ")


def batch_check(c: dict, limits: dict | None = None) -> tuple[bool, str]:
    """Пробная партия текущего товара (decision_current.yaml → trial_batch_cost_rub) против лимита; нет суммы → не проходит."""
    cost = c.get("trial_batch_cost_rub")
    if not cost:
        return False, "сумма пробной партии не задана (config/decision_current.yaml → trial_batch_cost_rub)"
    return trial_batch_ok(float(cost), limits)


def discovery_warning(c: dict, today: dt.date | None = None) -> str:
    """Поиск без даты окончания = бесконечный анализ (исследование ИИ-агентов 02.11): цикл DISCOVERY обязан кончиться решением."""
    if c.get("mode") != "DISCOVERY":
        return ""
    until = c.get("discovery_until")
    if not until:
        return "⚠️ режим DISCOVERY без discovery_until — задайте дату решения go/no-go"
    until = until if isinstance(until, dt.date) else dt.date.fromisoformat(str(until))
    left = (until - (today or dt.date.today())).days
    if left < 0:
        return (f"⛔ цикл поиска закончился {until}: на старых данных новых ниш не искать — /reshenie по текущему товару "
                "или новый цикл (CLAUDE.md «С новым токеном Saleflow») после «да» пользователя")
    return f"цикл поиска до {until} (осталось {left} дн.), затем решение go/no-go"


def coverage_note(c: dict) -> str:
    """[пользователь 26.11] DISCOVERY: новую нишу не называем, пока не проверены ВСЕ ниши (src/coverage.py)."""
    if c.get("mode") != "DISCOVERY":
        return ""
    try:
        from src.coverage import gate
        return gate()[1]
    except Exception as e:                                     # noqa: BLE001 — нет данных (CI): покрытие неизвестно = не проверено
        return f"⛔ покрытие не посчитано ({str(e)[:60]}) — новую нишу не называть"


def _out(c, g, decision, conf, blocked, nxt) -> dict:
    return {"product": c.get("current_product"), "niche": c.get("current_niche"), "mode": c.get("mode"),
            "decision": decision, "confidence": conf, "gates": g, "blocked_by": blocked, "next_action": nxt,
            "discovery": discovery_warning(c), "coverage": coverage_note(c), "trial_batch": batch_check(c)[1] if c.get("trial_batch_cost_rub") else ""}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--config", default=str(CFG))
    a = ap.parse_args()
    d = decide(load(Path(a.config)))
    if a.json:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return
    print(f"{d['product']} (ниша {d['niche']}), режим {d['mode']}")
    if d["discovery"]:
        print(d["discovery"])
    if d["coverage"]:
        print(d["coverage"])
    print(f"РЕШЕНИЕ: {d['decision']} (уверенность {d['confidence']})")
    if d["trial_batch"]:
        print(f"Пробная партия: {d['trial_batch']}")
    for k, v in d["gates"].items():
        print(f"  {k:<16} {v}")
    print(f"Блокирует: {', '.join(d['blocked_by']) or '—'}\nСледующее действие: {d['next_action']}")


if __name__ == "__main__":
    main()

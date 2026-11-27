"""Единая точка входа проекта (02.11.2026): 7 команд вместо 140 модулей. Внутри — уже проверенные модули, логика не переписана.

    python -m src.wb status                     # все источники: работает ли, сколько осталось, свежесть данных (0–1 запрос)
    python -m src.wb fbs-check                  # Saleflow fbs=1: полный ли октябрь против июля (кисти 437) — 2 запроса
    python -m src.wb collect [--limit 100]      # докачка ниш из очереди (хорошие/пограничные без товаров), стоп при запасе 50
    python -m src.wb screen                     # все ниши → сегменты → копилка → мастер-список (0 запросов)
    python -m src.wb check "<запрос>" ["<запрос2>"] [--sid N]   # живая выдача + ниша изнутри + строка мастер-списка
    python -m src.wb decide                     # решение по текущему товару + срок цикла поиска
    python -m src.wb daily [--tg]               # самообучение: СПП, когорта новичков, прогнозы против факта
    python -m src.wb analyze <sid> --query … --yuan-kw …   # досье: все источники проекта, ворота, решение
    python -m src.wb selftest                   # сквозная проверка проекта (офлайн, 0 запросов)

Порядок работы — README.md; правила — CLAUDE.md; сценарий анализа — /analiz.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import subprocess
import sys
from pathlib import Path

from src.project_cfg import get as P

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run(*args: str) -> int:
    print(f"$ python -m {' '.join(args)}")
    return subprocess.run([PY, "-m", *args], cwd=ROOT).returncode


def latest(pattern: str) -> Path | None:
    files = sorted(glob.glob(str(ROOT / pattern)))
    return Path(files[-1]) if files else None


def status() -> None:
    from src.wb_seller import ACC_NAME, collect_tokens
    print(f"СТАТУС ПРОЕКТА — {dt.date.today()}")
    # Saleflow
    try:
        from src.saleflow_stdio import Client
        c = Client()
        try:
            left = c.remaining()
            print(f"  Saleflow       ✅ работает, осталось {left} из 500 (резерв 50)")
        except Exception as e:                                 # noqa: BLE001 — узнаём причину у сервера
            try:
                msg = str(c.call("saleflow_connection_status", {}, cache=False))
            except Exception as e2:                            # noqa: BLE001
                msg = str(e2) or str(e)
            print(f"  Saleflow       ❌ {msg[:220]}")
        finally:
            c.close()
    except Exception as e:                                     # noqa: BLE001 — статус должен показать всё
        print(f"  Saleflow       ❌ не запускается: {str(e)[:110]}")
    # WB Seller API (без запросов)
    toks = collect_tokens()
    if toks:
        for k, v in toks.items():
            exp = v.get("exp").strftime("%Y-%m-%d") if v.get("exp") else "—"
            print(f"  WB Seller API  ✅ {k}: {ACC_NAME.get(v.get('acc'), v.get('acc'))}, до {exp}")
    else:
        print("  WB Seller API  ❌ нет токена в .env")
    # Bright Data
    try:
        from src.brightdata_client import month_used, usage
        used = month_used(usage())
        print(f"  Bright Data    ✅ за месяц {used}, осталось ≈ {5000 - used} из 5000 (стоп при 100)")
    except Exception as e:                                     # noqa: BLE001
        print(f"  Bright Data    ❓ {str(e)[:80]}")
    # Apify, Evirma
    from dotenv import dotenv_values
    env = dotenv_values(ROOT / ".env")
    print(f"  Apify          {'✅ ключ задан' if env.get('APIFY_TOKEN') else '❌ ключа нет'} (баланс: python -m src.apify_client me)")
    ev = latest("data/raw/evirma/*/ranges.json")
    if ev:
        age = (dt.date.today() - dt.date.fromisoformat(ev.parent.name)).days
        print(f"  Evirma (СПП)   {'✅' if age <= 14 else '⚠️'} снимок {ev.parent.name} ({age} дн.)")
    # данные и решения
    m = latest("data/processed/niche_master_*.json")
    if m:
        rows = json.load(open(m, encoding="utf-8"))
        cnt = {s: sum(r["status"] == s for r in rows) for s in ("ХОРОШАЯ", "ПОГРАНИЧНАЯ", "СЛАБАЯ", "ЛОВУШКА")}
        print(f"  Мастер-список  {m.name}: {cnt}")
    q = latest("data/processed/niche_collect_queue_*.json")
    if q:
        print(f"  Очередь сбора  {q.name}: {len(json.load(open(q, encoding='utf-8')))} ниш")
    print("  Данные продаж  июль 2026 — последний проверенный месяц (fbs-check покажет, полный ли октябрь)")
    from src.decision import decide, discovery_warning, load
    c = load()
    print(f"  Решение        {decide(c)['decision']} — {c.get('current_product', '')[:60]}; {discovery_warning(c)}")


def fbs_check(month: str | None = None) -> None:
    """Полный ли свежий месяц: продажи топ-500 месяца против того же месяца год назад (5 ниш, fbs=1) — без сезонного искажения.
    [аудит 26.11] раньше сравнивали июль с октябрём одной ниши: сезон выдавали за неполные данные."""
    import statistics
    from src.saleflow_stdio import Client
    today = dt.date.today()
    month = month or f"{today.year if today.month > 1 else today.year - 1}-{(today.month - 2) % 12 + 1:02d}"   # прошлый месяц
    y, m = map(int, month.split("-"))
    prev = f"{y - 1}-{m:02d}"
    niches = [437, 52, 811, 731, 7640]
    c = Client()
    try:
        c.guard(2 * len(niches))
        ratios = []
        for sid in niches:
            tot = {}
            for mm in (month, prev):
                d1, d2 = month_bounds(mm)
                r = c.call("wb_subject", {"subject_id": sid, "report": "products", "d1": d1, "d2": d2, "limit": 500})
                tot[mm] = sum(x.get("sales") or 0 for x in (r.get("data", []) if isinstance(r, dict) else []))
            ratio = tot[month] / tot[prev] if tot[prev] else 0
            ratios.append(ratio)
            print(f"  {sid}: {month} {tot[month]} / {prev} {tot[prev]} = {ratio:.2f}")
        med = statistics.median(ratios)
        print(f"  медиана {month} к {prev} = {med:.2f} → "
              + (f"месяц выглядит полным: data_month можно сдвинуть на {month} (после «да» пользователя)" if med >= 0.7
                 else "месяц заметно ниже прошлого года у большинства ниш — данные, вероятно, неполные: data_month не менять"))
    finally:
        c.close()


def collect(limit: int, d1: str, d2: str) -> None:
    from src.saleflow_stdio import Client
    q = latest("data/processed/niche_collect_queue_*.json")
    if not q:
        print("нет очереди: сначала python -m src.wb screen")
        return
    outdir = ROOT / "data" / "raw" / "saleflow" / "v3_products500"
    out100 = ROOT / "data" / "raw" / "saleflow" / "v3_products100"           # [аудит] топ-100 — отдельно, не под именем топ-500
    out100.mkdir(parents=True, exist_ok=True)
    todo = [x for x in json.load(open(q, encoding="utf-8"))
            if not (outdir / f"{x['id']}.json").exists() and not (out100 / f"{x['id']}.json").exists()][:limit]
    c = Client()
    try:
        c.guard(len(todo))
        for i, x in enumerate(todo, 1):
            dest = outdir
            try:
                r = c.call("wb_subject", {"subject_id": x["id"], "report": "products", "d1": d1, "d2": d2, "limit": 500})
            except RuntimeError as e:
                if "401" in str(e):                                   # токен — повтор не поможет, стоп без лишнего запроса
                    raise
                try:
                    r = c.call("wb_subject", {"subject_id": x["id"], "report": "products", "d1": d1, "d2": d2, "limit": 100})
                    dest = out100
                except RuntimeError as e2:                            # одна ниша упала — остальные собираем
                    print(f"  {i}/{len(todo)} {x['id']} {x['subject']}: ошибка {str(e2)[:120]}")
                    continue
            (dest / f"{x['id']}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            print(f"  {i}/{len(todo)} {x['id']} {x['subject']}: {len(r.get('data', [])) if isinstance(r, dict) else '?'} строк")
    finally:
        c.close()
    print("дальше: python -m src.wb screen")


def month_bounds(month: str) -> tuple[str, str]:
    import calendar
    y, m = map(int, month.split("-"))
    return f"{month}-01", f"{month}-{calendar.monthrange(y, m)[1]:02d}"


def collect_subjects(dry_run: bool = False) -> None:
    """Снимок ВСЕХ предметов WB на конец data_month (wb_subjects_list, 500 строк на запрос, ≈ 16 запросов) → мастер-список."""
    month = P("data_month")
    out = ROOT / "data" / "raw" / "saleflow" / "subjects" / month
    pages = [s for s in range(0, 8000, 500) if not (out / f"page_{s}.json").exists()]
    print(f"снимок предметов {month}: страниц к скачиванию {len(pages)} (= запросов Saleflow)")
    if dry_run or not pages:
        return
    from src.saleflow_stdio import Client
    out.mkdir(parents=True, exist_ok=True)
    c = Client()
    try:
        c.guard(len(pages))
        for s in pages:
            r = c.call("wb_subjects_list", {"date": month_bounds(month)[1], "start_row": s, "limit": 500,
                                            "sort": "revenue", "sort_dir": "desc"})
            (out / f"page_{s}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            n = len(r.get("data", [])) if isinstance(r, dict) else 0
            print(f"  страница {s}: {n} предметов")
            if n < 500:
                break
    finally:
        c.close()
    print("дальше: python -m src.niche_all (мастер-список) → python -m src.wb collect --full")


def collect_full(dry_run: bool = False, max_requests: int | None = None) -> None:
    """[пользователь 26.11] Полное покрытие: для КАЖДОЙ ниши M — карточки топ-500 за data_month и ряд по месяцам (36 мес).
    Дозапуск каждый день продолжает с места остановки (берёт только недостающее). 401 → стоп; 3 сбоя подряд → стоп."""
    from src import coverage
    from src.datastore import has_products
    month = P("data_month")
    d1, d2 = month_bounds(month)
    y, m = map(int, month.split("-"))
    t1 = f"{y - 3}-{m % 12 + 1:02d}-01" if m < 12 else f"{y - 2}-01-01"            # 36 мес до конца data_month
    st = coverage.status(month=month)
    todo = ([("products", x) for x in st["missing"] if not has_products(x["id"], month)]
            + [("trends", x) for x in st["missing"] if not coverage.has_trends(x["id"], month)])
    per_day = P("budgets.saleflow_daily_collect") or 450
    print(coverage.gate(st)[1])
    print(f"очередь: карточки {sum(k == 'products' for k, _ in todo)}, ряды {sum(k == 'trends' for k, _ in todo)}; "
          f"за запуск ≤ {per_day} запросов (config/project.yaml → budgets.saleflow_daily_collect)")
    if dry_run or not todo:
        return
    from src.saleflow_stdio import RESERVE, Client
    base = ROOT / "data" / "raw" / "saleflow"
    c, done, streak = Client(), 0, 0
    try:
        left = c.remaining()
        budget = max(0, min(per_day, max_requests or per_day, (left if left is not None else per_day) - RESERVE))
        print(f"осталось у Saleflow {left}, резерв {RESERVE} → в этом запуске {budget} запросов")
        for kind, x in todo[:budget]:
            try:
                if kind == "products":
                    dest = base / "products" / month / "top500"
                    try:
                        r = c.call("wb_subject", {"subject_id": x["id"], "report": "products", "d1": d1, "d2": d2, "limit": 500})
                    except RuntimeError as e:
                        if "401" in str(e):
                            raise
                        r = c.call("wb_subject", {"subject_id": x["id"], "report": "products", "d1": d1, "d2": d2, "limit": 100})
                        dest = base / "products" / month / "top100"
                else:
                    dest = base / "trends" / month
                    r = c.call("wb_subject", {"subject_id": x["id"], "report": "trends", "d1": t1, "d2": d2, "group_by": "month"})
                dest.mkdir(parents=True, exist_ok=True)
                (dest / f"{x['id']}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
                done, streak = done + 1, 0
                if done % 25 == 0:
                    print(f"  {done}/{min(budget, len(todo))} …", flush=True)
            except RuntimeError as e:
                if "401" in str(e):
                    print("Saleflow 401: токен недействителен — перевыпустить (Desktop\\Saleflow установка); стоп")
                    break
                streak += 1
                print(f"  {kind} {x['id']}: ошибка {str(e)[:100]}")
                if streak >= 3:
                    print("3 сбоя подряд — стоп (сбои тоже списывают квоту)")
                    break
    finally:
        c.close()
    state = {"date": str(dt.date.today()), "month": month, "requests_done": done}
    (ROOT / "data" / "processed" / "collect_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    from src.score import monthly
    monthly.cache_clear()
    print(f"сделано запросов: {done}. " + coverage.gate(coverage.status(month=month))[1])
    print("когда покрытие 100 %: python -m src.wb screen → /reshenie")


def screen() -> None:
    for args in (("src.screen_white", "--all", "--top", "0"), ("src.niche_pool",), ("src.niche_all",)):
        if run(*args):
            print("остановка: шаг завершился с ошибкой")
            return


def check(queries: list[str], sid: int | None, name: str) -> None:
    if queries:
        run("src.radar", "check", *queries, "--name", name)
    if sid:
        run("src.niche_inside", str(sid), "--month", "2026-07")
        m = latest("data/processed/niche_master_*.json")
        row = next((r for r in json.load(open(m, encoding="utf-8")) if r["id"] == sid), None) if m else None
        if row:
            print(f"мастер-список: {row['subject']} — {row['status']}; {'; '.join(row['why']) or 'все пороги'} → {row['todo']}")


def selftest() -> int:
    """Сквозная проверка «проект работает» — офлайн, 0 запросов к Saleflow и Bright Data."""
    from unittest import mock
    results = []

    def step(name, fn):
        try:
            msg = fn() or "ok"
            results.append(("WARN" if str(msg).startswith("ВНЕШНЕЕ") else "PASS", name, msg))   # [аудит] сбой Saleflow ≠ PASS
        except Exception as e:                                 # noqa: BLE001 — показать все шаги
            results.append(("FAIL", name, str(e)[:160]))

    def s_config():
        from src.project_cfg import get
        need = ["data_month", "master.rev_min", "pool.new_p25_min", "pool.min_cards", "pool.min_newcomers", "pool.econ_drr",
                "pool.econ_spp_cap", "dossier.loss_max", "budgets.saleflow_reserve", "benchmark.sid"]
        miss = [k for k in need if get(k) is None]
        assert not miss, f"нет ключей {miss}"
        return f"data_month {get('data_month')}"

    def s_files():
        out = []
        for pat in ("data/processed/niche_master_*.json", "data/processed/niche_pool_*.json", "data/processed/screen_white_*_all.json"):
            f = latest(pat)
            assert f, f"нет {pat} — python -m src.wb screen"
            out.append(f"{f.name}: {len(json.load(open(f, encoding='utf-8')))}")
        return "; ".join(out)

    def s_econ():
        from src import screen_white as sw
        from src.unit_econ import unit_economics
        from src.white_import import landed
        a = sw.econ(2500, 30, 0.6, 0.2, 15, 80, 15, 300)
        b = unit_economics(2500, landed(30, 0.2, 300), 0.6, sw.CFG, with_breakeven=False, buyout_pct=80,
                           ad_share_of_revenue_pct=15, commission_pct=15, tax_rate_pct=10)
        assert abs(a["net_profit"] - b["net_profit"]) < 0.01, "screen_white.econ ≠ unit_economics"
        return f"прибыль/шт {a['net_profit']:.0f} ₽ совпадает"

    def s_dossier():
        from src import dossier
        with mock.patch.object(dossier, "saleflow_blocks", return_value=({}, [], "selftest: Saleflow не вызывается")),              mock.patch.object(dossier, "card_facts", return_value={}):
            r = dossier.build(1142, ["петличный микрофон"], 30, None, save=False)
        assert r["decision"] in ("HOLD", "WATCHLIST", "REJECT"), f"решение {r['decision']} выше WATCHLIST без уникальности"
        assert r["bench_month"] is not None, "планка не посчиталась"     # 0 — честный ответ: в сегменте планки нет новичков (аудит 26.11)
        return f"1142 → {r['decision']}, ≈ {r['month_est']} ₽/мес против планки {r['bench_month']}"

    def s_decision():
        from src.decision import decide, discovery_warning, load
        c = load()
        return f"{decide(c)['decision']}; {discovery_warning(c)}"

    def s_tests():
        r = subprocess.run([PY, "-m", "unittest", "discover", "-s", "tests"], cwd=ROOT, capture_output=True, text=True)
        tail = (r.stderr or r.stdout).strip().splitlines()[-1:]
        assert r.returncode == 0, "тесты упали: " + " ".join(tail)
        return " ".join(tail)

    def s_saleflow():
        try:
            from src.saleflow_stdio import Client
            c = Client()
            try:
                return f"работает, осталось {c.remaining()}"
            finally:
                c.close()
        except Exception as e:                                 # noqa: BLE001 — внешний сервис, не ошибка кода
            return f"ВНЕШНЕЕ: {str(e)[:90]}"

    for name, fn in (("конфиг config/project.yaml", s_config), ("данные: мастер-список, копилка, сегменты", s_files),
                     ("экономика = unit_econ", s_econ), ("досье офлайн (1142)", s_dossier), ("решение текущего товара", s_decision),
                     ("юнит-тесты", s_tests), ("Saleflow (внешний)", s_saleflow)):
        step(name, fn)
    for st_, name, msg in results:
        print(f"  {'✅' if st_ == 'PASS' else '⚠️' if st_ == 'WARN' else '❌'} {name}: {msg}")
    fails = sum(r[0] == "FAIL" for r in results)
    warns = sum(r[0] == "WARN" for r in results)
    print(f"ИТОГ: {len(results) - fails - warns}/{len(results)} шагов PASS" + (f", {warns} внешних сбоев (данные рынка не обновляются)" if warns else ""))
    return fails


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "excel":           # аргументы (--check, --query …) отдаём модулю как есть: argparse.REMAINDER их не пропускает
        sys.exit(run("src.excel_report", *sys.argv[2:]))
    ap = argparse.ArgumentParser(description="Единая точка входа проекта WB")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("status")
    p = sp.add_parser("fbs-check")
    p.add_argument("--month", help="ГГГГ-ММ (по умолчанию — прошлый месяц)")
    sp.add_parser("coverage", help="проверено N из M ниш; без 100 %% новую нишу не называем")
    p = sp.add_parser("collect")
    p.add_argument("--full", action="store_true", help="полное покрытие: карточки + ряды для ВСЕХ ниш (дозапуск каждый день)")
    p.add_argument("--subjects", action="store_true", help="снимок всех предметов на конец data_month (≈ 16 запросов)")
    p.add_argument("--dry-run", action="store_true", help="только посчитать очередь, без запросов")
    p.add_argument("--max", type=int, help="не больше N запросов в этом запуске")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--d1", default="2026-07-01")
    p.add_argument("--d2", default="2026-07-31")
    sp.add_parser("screen")
    p = sp.add_parser("excel", help="Excel по всем нишам (wb.xlsx в Google Drive); --check, --query, --columns")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p = sp.add_parser("check")
    p.add_argument("queries", nargs="*")
    p.add_argument("--sid", type=int)
    p.add_argument("--name", default="check")
    p = sp.add_parser("analyze", help="досье ниши: все источники проекта в одном анализе")
    p.add_argument("sid", type=int, nargs="?")
    p.add_argument("--query", action="append", default=[], help="формулировка для живой выдачи (можно несколько)")
    p.add_argument("--yuan", type=float)
    p.add_argument("--price", type=float)
    p.add_argument("--top", type=int, help="досье для N лучших кандидатов копилки")
    p.add_argument("--yuan-kw", help="ключевые слова офферов 1688 через запятую (фильтр шумной выдачи)")
    p.add_argument("--offer", type=int, help="конкретный оффер 1688 — цена нужной комплектации (1 кредит, если не скачан)")
    p.add_argument("--abroad", help="доказательство спроса за рубежом (ссылка + цифра), если нет файла Exa")
    p.add_argument("--complaints", action="store_true", help="запустить разбор отзывов WB (бесплатно, 5–15 мин)")
    p.add_argument("--vol", type=float, help="объём упаковки, л (КП/замер), если в карточках WB нет габаритов")
    p.add_argument("--no-saleflow", action="store_true", help="не обращаться к Saleflow (сбой/401) — блоки 4–7 помечаются")
    sp.add_parser("decide")
    sp.add_parser("selftest", help="сквозная проверка проекта (офлайн)")
    p = sp.add_parser("daily")
    p.add_argument("--tg", action="store_true")
    a = ap.parse_args()
    if a.cmd == "status":
        status()
    elif a.cmd == "fbs-check":
        fbs_check(a.month)
    elif a.cmd == "coverage":
        run("src.coverage", "--missing", "15")
    elif a.cmd == "collect":
        if a.subjects:
            collect_subjects(a.dry_run)
        elif a.full:
            collect_full(a.dry_run, a.max)
        else:
            collect(a.limit, a.d1, a.d2)
    elif a.cmd == "screen":
        screen()
    elif a.cmd == "excel":
        run("src.excel_report", *a.rest)
    elif a.cmd == "check":
        check(a.queries, a.sid, a.name)
    elif a.cmd == "analyze":
        from src import dossier
        if a.top:
            dossier.batch(a.top)
        elif a.sid:
            kw = [k.strip() for k in a.yuan_kw.split(",")] if a.yuan_kw else None
            r = dossier.build(a.sid, a.query, a.yuan, a.price, kw, a.offer, a.abroad, a.complaints, a.vol, not a.no_saleflow)
            print(Path(ROOT / f"reports/dossier_{a.sid}_{dt.date.today()}.md").read_text(encoding="utf-8"))
            print(f"\n→ reports/dossier_{a.sid}_{dt.date.today()}.md; решение {r['decision']}")
        else:
            print("укажите sid или --top N")
    elif a.cmd == "selftest":
        sys.exit(1 if selftest() else 0)
    elif a.cmd == "decide":
        run("src.decision")
    else:
        run("src.learning", "daily", *(["--tg"] if a.tg else []))


if __name__ == "__main__":
    main()

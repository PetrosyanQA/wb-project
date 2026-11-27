"""Бесплатный дневной снимок публичных карточек конкурентов (запасной источник, пока Saleflow 401). Идея — wb-agent/competitors.py.

    python -m src.card_snapshot            # снимок по config/watch_437.yaml → competitors; печатает изменения к прошлому снимку

Что сравниваем: цена покупателя, рейтинг, число отзывов, остаток, название, бренд. Токен не нужен, 0 запросов Saleflow.
Снимки — data/processed/watch_437/public_snapshots/ГГГГ-ММ-ДД.json (не в git, `data/` обрабатывается отдельно).
⚠️ Эндпоинт card.wb.ru неофициальный: 1 повтор при сбое, потом стоп и сообщение. Блокировки и капчи не обходить.
Цена тут — публичная цена после СПП ЗРИТЕЛЯ, не цена продавца: для экономики не использовать (правило 3 CLAUDE.md).
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import sys
import time
from pathlib import Path

import requests

sys.stdout.reconfigure(encoding="utf-8")
CARD_URL = "https://card.wb.ru/cards/v2/detail?appType=1&curr=rub&dest=-1257786&nm={ids}"
FIELDS = ("price", "rating", "feedbacks", "stock", "name", "brand")


def parse(data: dict) -> dict[str, dict]:
    """Ответ card.wb.ru → {nmID: поля}. Цена в копейках → рубли."""
    products = ((data or {}).get("data") or {}).get("products") or (data or {}).get("products") or []
    out = {}
    for p in products:
        sizes = p.get("sizes") or []
        price = next((s["price"]["product"] / 100 for s in sizes if (s.get("price") or {}).get("product")), None)
        out[str(p["id"])] = {
            "name": p.get("name"), "brand": p.get("brand"), "price": price,
            "rating": p.get("reviewRating") or p.get("rating"), "feedbacks": p.get("feedbacks"),
            "stock": sum(st.get("qty", 0) for s in sizes for st in s.get("stocks", [])),
        }
    return out


def diff(old: dict, new: dict, labels: dict | None = None) -> list[str]:
    labels = labels or {}
    lines = []
    for nm, cur in new.items():
        prev = old.get(nm)
        tag = f"{nm} {labels.get(nm) or cur.get('brand') or ''}".strip()
        if prev is None:
            lines.append(f"новая карточка в слежке: {tag}")
            continue
        for k in FIELDS:
            if prev.get(k) != cur.get(k):
                lines.append(f"{tag}: {k} {prev.get(k)} → {cur.get(k)}")
    lines += [f"{nm}: карточка не вернулась (снята / нет в наличии?)" for nm in old if nm not in new]
    return lines


def fetch(ids: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 20):
        url = CARD_URL.format(ids=";".join(ids[i:i + 20]))
        for attempt in (1, 2):                                   # один повтор, дальше — стоп (не обходить блокировки)
            try:
                r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
                r.raise_for_status()
                out.update(parse(r.json()))
                break
            except (requests.RequestException, ValueError) as e:
                if attempt == 2:
                    raise RuntimeError(f"card.wb.ru не отвечает ({str(e)[:80]}) — стоп, не заменять догадками") from e
                time.sleep(3)
    return out


def run(ids_labels: dict[str, str], snap_dir: Path, today: dt.date | None = None) -> list[str]:
    snap_dir.mkdir(parents=True, exist_ok=True)
    today_f = snap_dir / f"{today or dt.date.today()}.json"
    prev = sorted(f for f in glob.glob(str(snap_dir / "*.json")) if Path(f) != today_f)
    old = json.load(open(prev[-1], encoding="utf-8")) if prev else {}
    new = fetch(list(ids_labels))
    json.dump(new, open(today_f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    head = f"== Публичные карточки конкурентов: проверено {len(new)} из {len(ids_labels)} =="
    if not old:
        return [head, "Первый снимок сохранён; изменения будут видны со следующего дня."]
    ch = diff(old, new, ids_labels)
    return [head] + (ch or ["Изменений с прошлого снимка нет."])


def main() -> None:
    from src.brush_watch import BASE, WATCH
    try:
        print("\n".join(run({str(k): v for k, v in WATCH.items()}, BASE / "public_snapshots")))
    except RuntimeError as e:
        print(f"⛔ {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

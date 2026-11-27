"""Проверка ответа агента против досье (аудит 26.11, R18): каждое число ответа должно быть в JSON досье. 0 запросов.

    python -m src.verify reports/analyst/437_2026-11-26.md                     # досье — самое свежее по нише из имени файла
    python -m src.verify ответ.md --dossier data/processed/dossier_437_2026-11-26.json

Число ответа «подтверждено», если оно точно (с учётом округления) есть в досье, в сегментах ниши или в файле, на который
ссылается ЭТА ЖЕ строка ответа (`config/launch.yaml`, `trends_437.json`…). Своё деление агента («×1,68, деление моё») — не подтверждено.
Не проверяются: даты, номера разделов, id ниши, числа в строках с меткой «НЕ ПРОВЕРЕНО» или «допущение».
Выход: список неподтверждённых чисел со строкой ответа; код выхода 1, если они есть — /pipeline возвращает ответ агенту.
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUM = re.compile(r"(?<![\w.\-])[-−]?(?:\d{1,3}(?:[  ]\d{3})+|\d+)(?:[.,]\d+)?(?![\w.])")   # пробел — только разделитель тысяч
SKIP_LINE = re.compile(r"НЕ ПРОВЕРЕНО|допущени|ДОПУЩЕНИЕ|^#|Самопроверка", re.I)
DATE = re.compile(r"\b20\d\d-\d\d(-\d\d)?\b|\b\d{1,2}\.\d{1,2}(\.\d{2,4})?\b")


def numbers_in(obj) -> list[float]:
    out = []
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, str):
        return [to_float(m) for m in NUM.findall(DATE.sub(" ", obj)) if to_float(m) is not None]
    if isinstance(obj, dict):
        for v in obj.values():
            out += numbers_in(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out += numbers_in(v)
    return out


def to_float(s: str) -> float | None:
    try:
        return float(s.replace(" ", "").replace(" ", "").replace(",", ".").replace("−", "-"))
    except ValueError:
        return None


def confirmed(x: float, known: list[float]) -> bool:
    """Точное совпадение с учётом округления в ответе: 2690 ↔ 2690.4, 14.2 ↔ 14.23, 12 % ↔ 0.12 (доли из досье)."""
    for k in known:
        if abs(x - k) < 0.051 or (abs(x) >= 100 and abs(x - k) <= 0.5):
            return True
        if abs(k) < 5 and abs(x - k * 100) < 0.51:                  # доля 0.12 в досье = 12 % в ответе
            return True
        if abs(x) >= 1000 and k and abs(x - round(k, -1)) < 0.51:    # «≈ 53 440» при 53 437 в источнике
            return True
    return False


BAND = re.compile(r"\d[\d  ]*\s*[–-]\s*\d[\d  ]*\s*₽")         # границы ценовых полос «1 500–2 000 ₽» — не утверждение
NOISE = {401.0, 429.0, 500.0}                                       # коды ответа API
REF = re.compile(r"`([\w./\-]+\.(?:json|ya?ml|md|csv))`")


def file_numbers(ref: str) -> list[float]:
    """Числа файла проекта по ссылке из ответа (`config/launch.yaml`, `trends_437.json`); не найден / огромный — []."""
    name = Path(ref.replace("\\", "/")).name
    cands = [ROOT / ref] + sorted(ROOT.glob(f"**/{name}"))[:1]
    p = next((c for c in cands if c.is_file() and ".venv" not in str(c)), None)
    if not p or p.stat().st_size > 5_000_000:
        return []
    try:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        return numbers_in(json.loads(txt)) if p.suffix == ".json" else numbers_in(txt)
    except (ValueError, OSError):
        return []


def segment_numbers(sid: int | None) -> list[float]:
    f = sorted(glob.glob(str(ROOT / "data/processed/screen_white_*_all.json")))
    if not (sid and f):
        return []
    return numbers_in([s for s in json.load(open(f[-1], encoding="utf-8")) if s.get("id") == sid])


def check(answer: str, dossier: dict, ignore: set[float], extra: list[float] | None = None) -> list[tuple[float, str]]:
    """Число строки подтверждают: досье, сегменты ниши (extra) и ТОЛЬКО те файлы, на которые ссылается эта же строка."""
    base = numbers_in(dossier) + (extra or [])
    bad = []
    for line in answer.splitlines():
        if SKIP_LINE.search(line):
            continue
        known = base + [n for r in set(REF.findall(line)) for n in file_numbers(r)]
        for m in NUM.findall(DATE.sub(" ", BAND.sub(" ", line))):
            x = to_float(m)
            if (x is None or x in ignore or x in NOISE or (abs(x) < 10 and float(x).is_integer())   # пункты списков, «3 причины»
                    or (2000 <= x <= 2100 and float(x).is_integer())):                                # годы
                continue
            if not confirmed(x, known):
                bad.append((x, line.strip()[:160]))
    return bad


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("answer")
    ap.add_argument("--dossier")
    a = ap.parse_args()
    text = Path(a.answer).read_text(encoding="utf-8")
    sid = re.search(r"(?:dossier_|analyst/|/)(\d{2,6})_", a.answer.replace("\\", "/"))
    f = a.dossier or (sorted(glob.glob(str(ROOT / f"data/processed/dossier_{sid.group(1)}_*.json")))[-1:] or [None])[0] if sid else a.dossier
    if not f:
        print("нет JSON досье: сначала python -m src.wb analyze <ниша> (досье — единственный источник чисел для агентов)")
        return 2
    d = json.load(open(f, encoding="utf-8"))
    bad = check(text, d, {float(d.get("sid") or 0)}, segment_numbers(d.get("sid")))
    print(f"досье: {Path(f).name}; неподтверждённых чисел: {len(bad)}")
    for x, line in bad:
        print(f"  {x:g} ← «{line}»")
    if bad:
        print("→ каждое число — из досье, либо строка с пометкой «НЕ ПРОВЕРЕНО» / «допущение» и источником")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

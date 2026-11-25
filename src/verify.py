"""Проверка ответа агента против досье (аудит 26.11, R18): каждое число ответа должно быть в JSON досье. 0 запросов.

    python -m src.verify reports/analyst/437_2026-11-26.md                     # досье — самое свежее по нише из имени файла
    python -m src.verify ответ.md --dossier data/processed/dossier_437_2026-11-26.json

Число ответа «подтверждено», если в досье есть значение, отличающееся не больше чем на 1 % (или на 1 для малых чисел).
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
    tol = max(1.0, abs(x) * 0.01)
    return any(abs(x - k) <= tol or abs(x - k * 100) <= tol or abs(x * 100 - k) <= tol for k in known)   # доли ↔ проценты


def check(answer: str, dossier: dict, ignore: set[float]) -> list[tuple[float, str]]:
    known = numbers_in(dossier)
    bad = []
    for line in answer.splitlines():
        if SKIP_LINE.search(line):
            continue
        for m in NUM.findall(DATE.sub(" ", line)):
            x = to_float(m)
            if x is None or x in ignore or (abs(x) < 10 and float(x).is_integer()):     # пункты списков, «3 причины»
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
    bad = check(text, d, {float(d.get("sid") or 0)})
    print(f"досье: {Path(f).name}; неподтверждённых чисел: {len(bad)}")
    for x, line in bad:
        print(f"  {x:g} ← «{line}»")
    if bad:
        print("→ каждое число — из досье, либо строка с пометкой «НЕ ПРОВЕРЕНО» / «допущение» и источником")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

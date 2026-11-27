"""Отзывы покупателей WB из кабинета: неотвеченные + ответ (идея из wb-agent, 27.11.2026).

    python -m src.wb_feedbacks list [--take 20]            # неотвеченные отзывы, только чтение, 0 ₽
    python -m src.wb_feedbacks reply <id> "<текст>"         # СУХОЙ ПРОГОН: печатает, что будет отправлено
    python -m src.wb_feedbacks reply <id> "<текст>" --yes   # реальная отправка — ТОЛЬКО после «да» пользователя в чате

Ответ покупателю публичный (= публикация, правило 8 CLAUDE.md), поэтому без --yes ничего не уходит.
Нужен токен с правом «Вопросы и отзывы» (бит 7); клиент `WBSellerClient` сам выберет токен и покажет понятную ошибку при 401/403.
Пути API — по wb-agent/wb.py [допущение: не проверены живым запросом, пока нет токена с этим правом].
"""
from __future__ import annotations

import argparse
import sys

sys.stdout.reconfigure(encoding="utf-8")


def parse(resp: dict) -> list[dict]:
    """Ответ WB → плоский список (id, оценка, товар, текст, плюсы, минусы, дата)."""
    out = []
    for f in ((resp or {}).get("data") or {}).get("feedbacks") or []:
        out.append({"id": f.get("id"), "stars": f.get("productValuation"),
                    "product": (f.get("productDetails") or {}).get("productName", ""),
                    "text": f.get("text") or "", "pros": f.get("pros") or "", "cons": f.get("cons") or "",
                    "date": f.get("createdDate", "")})
    return out


def render(items: list[dict]) -> str:
    if not items:
        return "Неотвеченных отзывов нет."
    lines = [f"== {len(items)} неотвеченных отзывов =="]
    for f in items:
        body = f["text"] or "(без текста)"
        lines.append(f"[{f['id']}] {f['stars']}★ {f['product']}\n    {body} | плюсы: {f['pros'] or '—'} | минусы: {f['cons'] or '—'}")
    return "\n".join(lines)


def list_unanswered(client, take: int = 20) -> list[dict]:
    r = client.request("GET", "feedbacks", "/api/v1/feedbacks",
                       {"isAnswered": "false", "take": take, "skip": 0, "order": "dateDesc"}, ttl=0)
    return parse(r)


def reply(client, fid: str, text: str, yes: bool = False) -> str:
    """Без yes — сухой прогон (ничего не отправляется). Возвращает сообщение для печати."""
    if not text.strip():
        raise ValueError("пустой текст ответа")
    if not yes:
        return f"[DRY RUN] ответ на отзыв {fid}: {text!r}\nОтправка — только с --yes и после «да» пользователя."
    client.request("POST", "feedbacks", "/api/v1/feedbacks/answer", body={"id": fid, "text": text}, ttl=0)
    return f"Отправлено: отзыв {fid}."


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list")
    s.add_argument("--take", type=int, default=20)
    s = sub.add_parser("reply")
    s.add_argument("id")
    s.add_argument("text")
    s.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    from src.wb_seller import WBError, WBSellerClient
    try:
        client = WBSellerClient(quiet=True)
        print(render(list_unanswered(client, a.take)) if a.cmd == "list" else reply(client, a.id, a.text, a.yes))
    except WBError as e:
        print(f"⛔ {e}\nНе обходить: перевыпустить токен с правом «Вопросы и отзывы» (.env).")
        sys.exit(1)


if __name__ == "__main__":
    main()

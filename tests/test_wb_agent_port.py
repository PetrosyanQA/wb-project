"""Перенос идей wb-agent (27.11.2026): отзывы, снимок публичных карточек, сухой прогон. Без сети."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import card_snapshot as cs
from src import wb_feedbacks as fb


class FakeClient:
    def __init__(self):
        self.calls = []

    def request(self, method, host, path, params=None, body=None, ttl=None, force=False):
        self.calls.append((method, host, path, body))
        return {"data": {"feedbacks": [{"id": "a1", "productValuation": 2, "text": "порвалась",
                                        "productDetails": {"productName": "Кисти"}}]}}


class FeedbacksTest(unittest.TestCase):
    def test_parse_and_render(self):
        items = fb.list_unanswered(FakeClient())
        self.assertEqual(items[0]["id"], "a1")
        self.assertIn("порвалась", fb.render(items))
        self.assertEqual(fb.render([]), "Неотвеченных отзывов нет.")

    def test_reply_dry_run_sends_nothing(self):
        c = FakeClient()
        msg = fb.reply(c, "a1", "Спасибо!")
        self.assertIn("DRY RUN", msg)
        self.assertEqual(c.calls, [])

    def test_reply_yes_posts_once(self):
        c = FakeClient()
        fb.reply(c, "a1", "Спасибо!", yes=True)
        self.assertEqual(c.calls, [("POST", "feedbacks", "/api/v1/feedbacks/answer", {"id": "a1", "text": "Спасибо!"})])

    def test_empty_reply_rejected(self):
        with self.assertRaises(ValueError):
            fb.reply(FakeClient(), "a1", "  ")


def _resp(price_kop, feedbacks, qty):
    return {"data": {"products": [{"id": 1, "name": "Набор", "brand": "B", "reviewRating": 4.8, "feedbacks": feedbacks,
                                   "sizes": [{"price": {"product": price_kop}, "stocks": [{"qty": qty}]}]}]}}


class SnapshotTest(unittest.TestCase):
    def test_parse_price_in_rub(self):
        p = cs.parse(_resp(139000, 10, 7))["1"]
        self.assertEqual((p["price"], p["stock"], p["feedbacks"]), (1390.0, 7, 10))

    def test_diff_changes_new_and_gone(self):
        old, new = cs.parse(_resp(139000, 10, 7)), cs.parse(_resp(129000, 12, 7))
        d = cs.diff(old, new)
        self.assertTrue(any("price 1390.0 → 1290.0" in x for x in d))
        self.assertTrue(any("feedbacks 10 → 12" in x for x in d))
        self.assertTrue(any("новая карточка" in x for x in cs.diff({}, new)))
        self.assertTrue(any("не вернулась" in x for x in cs.diff(old, {})))

    def test_run_first_then_second_snapshot(self):
        import datetime as dt
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(cs, "fetch", return_value=cs.parse(_resp(139000, 10, 7))):
                first = cs.run({"1": "тест"}, Path(t), dt.date(2026, 11, 26))
            self.assertIn("Первый снимок", first[1])
            with mock.patch.object(cs, "fetch", return_value=cs.parse(_resp(129000, 10, 7))):
                second = cs.run({"1": "тест"}, Path(t), dt.date(2026, 11, 27))
            self.assertTrue(any("price" in x for x in second))


if __name__ == "__main__":
    unittest.main()

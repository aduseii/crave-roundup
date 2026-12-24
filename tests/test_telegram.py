"""Offline checks for alert formatting, ordering and Telegram delivery."""
import datetime as dt
import os
import re
import unittest
from unittest.mock import Mock, patch

import roundup as r


class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.now = r.now_utc()
        self.story = dict(primary=dict(title="Maple Street & Friends", outlet="TVLine",
                          summary="The cast will return to the studio in January to film another season."),
                          key="fixture", breaking=["Renewal"], time=self.now - dt.timedelta(hours=2),
                          first_seen=self.now - dt.timedelta(minutes=119),
                          sources=[("TVLine", "https://example.org/news")])

    def test_card(self):
        card = r.alert_text(self.story)
        self.assertIn("NEWS UPDATE", card)
        self.assertIn("Street &amp; Friends", card)
        self.assertIn("January", card)
        self.assertEqual(card.buttons[0][0]["url"], "https://example.org/news")
        self.assertEqual(card.buttons[1][0]["copy_text"]["text"], self.story["primary"]["title"])

    def test_priority(self):
        normal = dict(self.story, breaking=[], time=self.now)
        old = dict(normal, time=self.now - dt.timedelta(minutes=30))
        self.assertEqual(sorted([old, normal, self.story], key=r.telegram_priority),
                         [self.story, normal, old])

    def test_exclusion(self):
        with patch.object(r, "SKIP_ALERT", [re.compile("shoppers")]):
            self.assertFalse(r.telegram_allowed(dict(title="Renewed deal for shoppers")))
            self.assertTrue(r.telegram_allowed(dict(title="Maple Street Renewed")))

    @patch.dict(os.environ, TELEGRAM_BOT_TOKEN="fixture")
    @patch.dict(r._TG_CHAT, {"id": "fixture"}, clear=True)
    @patch.object(r.SESSION, "post")
    def test_bad_keyboard(self, post):
        ok = Mock(status_code=200)
        ok.json.return_value = {"ok": True}
        post.side_effect = [Mock(status_code=400), ok]
        self.assertTrue(r.send_telegram(r.alert_text(self.story)))
        data = post.call_args.kwargs["data"]
        self.assertIn("https://example.org/news", data["text"])
        self.assertNotIn("reply_markup", data)

    @patch.dict(os.environ, TELEGRAM_BOT_TOKEN="fixture")
    @patch.dict(r._TG_CHAT, {"id": "fixture"}, clear=True)
    @patch.object(r.SESSION, "post")
    def test_rate_limit(self, post):
        post.return_value.status_code = 429
        post.return_value.json.return_value = {"parameters": {"retry_after": 25}}
        self.assertFalse(r.send_telegram(r.TelegramMessage("test", photo="https://example.org/p.jpg")))
        self.assertFalse(r.send_telegram("test"))
        post.assert_called_once()

    @patch.dict(os.environ, TELEGRAM_BOT_TOKEN="fixture")
    @patch.dict(r._TG_CHAT, {"id": "fixture"}, clear=True)
    @patch.object(r.SESSION, "post")
    def test_unconfirmed(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"ok": False}
        self.assertFalse(r.send_telegram("test"))

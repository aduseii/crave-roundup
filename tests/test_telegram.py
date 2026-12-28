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
        self.assertEqual(card.buttons[1][0]["copy_text"]["text"], "https://example.org/news")
        self.assertEqual(card.buttons[1][1]["copy_text"]["text"], self.story["primary"]["title"])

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

    @patch.dict(os.environ, TELEGRAM_BOT_TOKEN="fixture")
    @patch.dict(r._TG_CHAT, {"id": "fixture"}, clear=True)
    @patch.object(r.SESSION, "post")
    def test_digest_fallback_keeps_source_links(self, post):
        success = Mock(status_code=200)
        success.json.return_value = {"ok": True}
        post.side_effect = [Mock(status_code=400), success]
        message = r.TelegramMessage('<a href="https://instagram.com/p/XYZ/">Instagram</a>',
                    [[{"text": "Copy news link", "copy_text": {"text": "https://example.org/news"}}]])
        self.assertTrue(r.send_telegram(message))
        fallback = post.call_args.kwargs["data"]["text"]
        self.assertIn("https://example.org/news", fallback)
        self.assertIn("https://instagram.com/p/XYZ/", fallback)

    @patch.dict(os.environ, TELEGRAM_BOT_TOKEN="fixture")
    @patch.dict(r._TG_CHAT, {"id": "fixture"}, clear=True)
    @patch.object(r.SESSION, "post")
    def test_rate_limit_survives_restart(self, post):
        import tempfile
        from pathlib import Path
        post.return_value.status_code = 429
        post.return_value.json.return_value = {"parameters": {"retry_after": 180}}
        self.assertFalse(r.send_telegram("test"))
        with tempfile.TemporaryDirectory() as tmp, patch.object(r, "STATE_FILE", Path(tmp) / "state.json"):
            r.save_state({"alerted": {}})
            r._TG_CHAT.clear()
            r._TG_CHAT["id"] = "fixture"
            r.restore_telegram_cooldown(r.load_state())
            self.assertFalse(r.send_telegram("test"))
        post.assert_called_once()

    def test_distinct_hard_events(self):
        def item(i, title, tags, shows):
            return dict(id=i, title=title, tags=tags, shows=shows, people=["Dana Fictional"],
                        source_type="rss", kind="article", outlet="TVLine", link="https://example.org/" + i,
                        published=r.iso(self.now), first_seen=r.iso(self.now), strong=True, relevant=True)
        a = item("a", "Dana Fictional's Maple Street renewed", ["Renewal"], ["Maple Street"])
        b = item("b", "Dana Fictional's Oak Lane renewed", ["Renewal"], ["Oak Lane"])
        c = item("c", "Dana Fictional's Maple Street cancelled", ["Cancel/End"], ["Maple Street"])
        d = item("d", "Maple Street gets second season renewal", ["Renewal"], ["Maple Street"])
        clusters = r.build_clusters([a,b,c,d])
        self.assertEqual(len(clusters), 3)
        copies = next(c for c in clusters if len(c["members"]) == 2)
        alerted = {"a": r.iso(self.now)}
        self.assertTrue(r.already_alerted(copies, alerted))
        self.assertEqual(set(alerted), {"a","d"})
        self.assertNotIn("Death", r.tag_title("Dana Fictional remembered 16 years after she died"))
        self.assertIn("Death", r.tag_title("Dana Fictional dies at 80"))

    def test_queue_keeps_breaking_separate_from_already_sent_routine(self):
        def item(i, title, tags):
            return dict(id=i, title=title, tags=tags, shows=["Maple Street"], people=["Dana Fictional"],
                        source_type="rss", kind="article", outlet="TVLine", link="https://example.org/" + i,
                        published=r.iso(self.now), first_seen=r.iso(self.now), strong=True, relevant=True)
        routine = item("a", "Maple Street star Dana Fictional talks season 2", [])
        renewal = item("b", "Maple Street star Dana Fictional confirms season 2 renewal", ["Renewal"])
        copy = item("c", "Maple Street renewed for season 2", ["Renewal"])
        state = {"alerted": {"a": r.iso(self.now)}}
        with patch.object(r, "telegram_clusters", return_value=r.build_clusters([routine, renewal, copy])):
            queue, reports = r.alert_queues(state, self.now, {"telegram": {"all_comedy_stories": True}},
                                            r.build_clusters([renewal]))
        self.assertEqual(len(queue), 1)
        self.assertEqual({m["id"] for m in queue[0]["members"]}, {"b", "c"})
        self.assertFalse(reports)

import unittest
from unittest.mock import patch
import roundup as r


class CatchUp(unittest.TestCase):
    def setUp(self):
        self.now = r.parse_iso('2026-12-25T07:01:00Z')
        self.state = {'alerted': {}}
        self.story = dict(people=['Actor'], breaking=[], sources=[('Outlet', 'https://example.com/a')],
                          primary={'title': 'Actor & cast'}, members=[dict(id='1', title='Actor',
                          summary='on Instagram Stories', ig_link='https://instagram.com/p/XYZ/')])

    def test_gmt_boundaries(self):
        for h, expected in [(0,21), (6,21), (7,7), (13,7), (14,14), (20,14), (21,21), (23,21)]:
            slot = r.instagram_slot(self.now.replace(hour=h))
            self.assertEqual((slot.day, slot.hour), (24 if h < 7 else 25, expected))

    def test_routine_only(self):
        self.assertTrue(r.instagram_report(self.story))
        self.assertFalse(r.instagram_report(dict(self.story, breaking=['Renewal'])))
        self.assertFalse(r.instagram_report(dict(self.story, members=[dict(title='Other article')])))
        self.assertTrue(r.instagram_report(dict(self.story, members=[dict(title='Actor on Instagram Stories')])))

    @patch.object(r, 'save_state')
    @patch.object(r, 'send_telegram', side_effect=[False, True])
    def test_retry_no_repeats(self, send, save):
        run = lambda t: r.instagram_digest(self.state, [self.story], t, {})
        self.assertEqual(run(self.now), 0)
        self.assertFalse(self.state['alerted'])
        self.assertEqual(run(self.now), 1)
        self.assertIn('Actor &amp; cast', send.call_args.args[0])
        self.assertIn('https://instagram.com/p/XYZ/', send.call_args.args[0])
        self.assertEqual(run(self.now), 0)
        self.assertEqual(run(self.now.replace(hour=14)), 0)
        self.assertEqual(send.call_count, 2)

    @patch.object(r, 'send_telegram')
    def test_empty_and_between_slots(self, send):
        r.instagram_digest(self.state, [], self.now, {})
        r.instagram_digest(self.state, [self.story], self.now.replace(hour=13), {})
        send.assert_not_called()

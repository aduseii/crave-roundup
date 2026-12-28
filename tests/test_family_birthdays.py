import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import roundup as r


def wd(**fields):
    return {k: {"value": v} for k, v in fields.items()}


class FamilyBirthdayTests(unittest.TestCase):
    today = dt.date(2026, 5, 5)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name)
        self.addCleanup(patch.stopall)
        patch.object(r, "CONFIG_DIR", self.config).start()
        self.public = wd(child="https://www.wikidata.org/entity/Q123", name="Public Adult",
                         date="2000-05-05T00:00:00Z", parentName="Sitcom Star",
                         gender="female", article="https://en.wikipedia.org/wiki/Public_Adult",
                         source="https://example.org/bio", shows="Show A|Show B")
        self.curated = dict(name="Example", parent="Comedy Star", birthday="2016-05-05",
                            relationship="son", shows=["Show C"], source="https://example.org/tribute",
                            source_name="Parent's public tribute", parent_shared=True)

    def save(self, rows):
        (self.config / "family_birthdays.json").write_text(json.dumps(rows))

    def test_public_and_curated(self):
        self.save([self.curated, dict(self.curated, name="Unverified Child", parent_shared=False),
                   dict(self.curated, name="Wrong day", birthday="2016-05-06"),
                   dict(self.curated, name="No source", source="")])
        with patch.object(r, "sparql", return_value=[self.public]) as query:
            out = r.family_birthdays(self.today, [])
        self.assertEqual({(b["name"], b["years"]) for b in out}, {("Example", 10), ("Public Adult", 26)})
        self.assertIn("P40", query.call_args.args[0])
        self.assertEqual(query.call_args.kwargs["timeout"], 15)
        page = r.anniv_html({"family_birthdays": out}, self.today)
        self.assertIn("Family birthday caption", page)
        self.assertIn("Show C", page)
        self.assertIn("https://example.org/tribute", page)
        self.assertIn("turns 10 today", page)
        self.assertEqual(r.anniv_total({"family_birthdays": out}), 2)

    def test_source_failure_keeps_curated(self):
        self.save([self.curated])
        health = []
        with patch.object(r, "sparql", side_effect=RuntimeError("timeout")):
            out = r.family_birthdays(self.today, health)
        self.assertEqual(len(out), 1)
        self.assertFalse(health[-1]["ok"])

    def test_automatic_excludes_minors_and_missing_sources(self):
        with patch.object(r, "sparql", return_value=[dict(self.public, date={"value": "2015-05-05"}),
                         dict(self.public, source={"value": ""})]):
            self.assertFalse(r.family_birthdays(self.today, []))

    def test_duplicate_curated_entry(self):
        self.save([self.curated, self.curated])
        with patch.object(r, "sparql", return_value=[]):
            self.assertEqual(len(r.family_birthdays(self.today, [])), 1)


if __name__ == "__main__":
    unittest.main()

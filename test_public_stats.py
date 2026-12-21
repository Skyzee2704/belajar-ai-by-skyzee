"""Hitung katalog dari salinan sementara tanpa mengubah sumber atau mengakses Postgres."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from preview import admin, bot


class PublicStatsTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data.json"
        self.enterContext(patch.object(bot, "APP_DATA_PATH", self.path))
        self.enterContext(patch.object(admin, "_public_users_cache", (5, float("inf"))))
        self.repo = {"name": "old", "skills": 17, "examples": ["slide"]}
        self.data = {"categories": [{"name": "Original", "repos": [self.repo]}],
                     "tutorials": [], "marketplaces": []}

    def get(self, path="/api/public/stats"):
        handler = object.__new__(admin.handler)
        handler.path = path
        handler._send_json = Mock()
        handler.do_GET()
        status, payload, _ = handler._send_json.call_args.args
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["total_users"], 5)
        self.assertIn("updated_at", payload)
        self.assertEqual(payload["service"], "belajar-ai")
        return payload

    def save(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def test_additions_in_same_process(self):
        self.save()
        before = self.get()
        self.assertEqual(before["skills_and_tools"], 18)
        self.data["categories"].append({"name": "New", "repos": [
            {"name": "tool", "skills": 0}, {"name": "pack", "extra_skills": ["one", "two"]},
        ]})
        self.data["tutorials"].append({"id": "intro"})
        self.data["marketplaces"].append({"id": "store"})
        self.save()
        for route in ("/api/public/stats", "/api/stats", "/api/index.py?public_api=stats"):
            updated = self.get(route)
            self.assertEqual(updated.keys(), before.keys())
            self.assertEqual(updated["repos"], 3)
            self.assertEqual(updated["categories"], 2)
            self.assertEqual(updated["attributed_skills"], 19)
            self.assertEqual(updated["skills_and_tools"], 22)
            self.assertEqual(updated["tutorials"], 1)
            self.assertEqual(updated["marketplaces"], 1)

    def test_extra_skills_do_not_replace_legacy_counts_or_double_count(self):
        self.repo["extra_skills"] = ["Slide", " edit-audio ", "EDIT-AUDIO", ""]
        self.data["categories"].append({"repositories": [
            {"skills_from_this_repo": {"count": 4, "examples": ["a"]}, "extra_skills": ["b"]}
        ]})
        self.save()
        for _ in range(2):
            self.assertEqual(self.get()["attributed_skills"], 23)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), self.data)
        self.repo["extra_skills"] = []
        self.save()
        self.assertEqual(self.get()["attributed_skills"], 22)

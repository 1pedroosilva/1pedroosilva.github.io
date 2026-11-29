import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))

import gerar_cronologia


class BuildSvgTests(unittest.TestCase):
    def test_builds_accessible_svg_with_recent_daily_activity(self):
        data = {
            "window_days": 120,
            "repositories": [
                {
                    "repo": "owner/cvm",
                    "label": "pipeline & dados",
                    "commits": [
                        {"date": "2026-07-01T10:00:00Z", "sha": "old"},
                        {"date": "2026-11-28T10:00:00Z", "sha": "one"},
                        {"date": "2026-11-29T10:00:00Z", "sha": "two"},
                    ],
                },
                {
                    "repo": "owner/skills",
                    "label": "skills",
                    "commits": [{"date": "2026-11-27T10:00:00Z", "sha": "three"}],
                },
                {
                    "repo": "owner/eval",
                    "label": "avaliação",
                    "commits": [{"date": "2026-11-26T10:00:00Z", "sha": "four"}],
                },
            ],
            "milestones": [
                {
                    "repo": "owner/cvm",
                    "date": "2026-11-29",
                    "label": "marco recente",
                    "side": "above",
                }
            ],
        }

        light = gerar_cronologia.build_svg(data, dark=False)
        dark = gerar_cronologia.build_svg(data, dark=True)
        root = ET.fromstring(light)
        ns = {"svg": "http://www.w3.org/2000/svg"}

        self.assertEqual(root.attrib["role"], "img")
        self.assertEqual(len(root.findall(".//svg:circle[@class='a']", ns)), 4)
        self.assertIn("pipeline &amp; dados", light)
        self.assertNotEqual(light, dark)
        self.assertIn("#151B19", dark)

    def test_panorama_keeps_all_history_and_expands_horizontally(self):
        data = {
            "window_days": 120,
            "repositories": [
                {
                    "repo": "owner/cvm",
                    "label": "pipeline cvm",
                    "commits": [
                        {"date": "2024-01-01T10:00:00Z", "sha": "old"},
                        {"date": "2026-11-29T10:00:00Z", "sha": "new"},
                    ],
                }
            ],
            "milestones": [],
        }

        panorama = gerar_cronologia.build_panorama_svg(data, dark=False)
        root = ET.fromstring(panorama)
        ns = {"svg": "http://www.w3.org/2000/svg"}

        self.assertGreater(int(root.attrib["width"]), 9000)
        self.assertEqual(len(root.findall(".//svg:circle[@class='a']", ns)), 2)
        self.assertIn("em todo o histórico disponível", panorama)
        self.assertIn(">1 jan 2024</text>", panorama)
        activity_lines = root.findall(".//svg:line[@class='a']", ns)
        self.assertEqual(len(activity_lines), 1)
        self.assertEqual(activity_lines[0].attrib["stroke-width"], "1.5")
        count_label = next(
            element for element in root.findall(".//svg:text", ns)
            if element.text == "2 commits"
        )
        self.assertGreater(
            float(count_label.attrib["x"]),
            float(activity_lines[0].attrib["x2"]),
        )

    @patch("gerar_cronologia.api_get")
    def test_fetch_commits_sorts_by_instant_across_timezones(self, api_get):
        api_get.return_value = [
            {
                "sha": "later",
                "commit": {
                    "author": {"date": "2026-11-29T10:00:00-05:00"},
                    "message": "later commit",
                },
                "html_url": "https://github.com/owner/repo/commit/later",
            },
            {
                "sha": "earlier",
                "commit": {
                    "author": {"date": "2026-11-29T14:30:00Z"},
                    "message": "earlier commit",
                },
                "html_url": "https://github.com/owner/repo/commit/earlier",
            },
        ]

        commits = gerar_cronologia.fetch_commits("owner/repo")

        self.assertEqual([commit["sha"] for commit in commits], ["earlier", "later"])


if __name__ == "__main__":
    unittest.main()

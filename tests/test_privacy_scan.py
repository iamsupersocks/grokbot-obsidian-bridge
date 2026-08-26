from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from privacy_scan import scan_text, scan_tree


class PrivacyScanTests(unittest.TestCase):
    def test_repo_tree_is_clean(self) -> None:
        findings = scan_tree(ROOT)
        self.assertEqual(findings, [])

    def test_detects_assignment_secret(self) -> None:
        findings = scan_text("secret=supersecretvalue\n", relpath="demo.env")
        self.assertTrue(any(item["rule"] == "assignment-secret" for item in findings))

    def test_public_x_status_url_is_not_a_private_id(self) -> None:
        findings = scan_text(
            "https://x.com/coreyganim/status/2092559429275447742",
            relpath="README.md",
        )
        self.assertFalse(any(item["rule"] == "snowflake-id" for item in findings))


if __name__ == "__main__":
    unittest.main()

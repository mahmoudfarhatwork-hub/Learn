from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))

from labs import ALLOWED_ORIGINS, CSRF_FIXTURE_TOKEN, LocalDefensiveLabs, make_demo_jwt  # noqa: E402


class LocalDefensiveLabTests(unittest.TestCase):
    def setUp(self) -> None:
        self.labs = LocalDefensiveLabs()

    def tearDown(self) -> None:
        self.labs.close()

    def test_csrf_requires_allowed_origin_and_token(self) -> None:
        allowed = self.labs.attempt("csrf", ["http://127.0.0.1:8000", CSRF_FIXTURE_TOKEN])
        denied = self.labs.attempt("csrf", ["https://untrusted.example", ""])
        self.assertTrue(allowed["ok"])
        self.assertTrue(denied["ok"])
        self.assertEqual(denied["details"]["control_status"], 403)

    def test_cors_uses_exact_origin_allowlist(self) -> None:
        self.assertTrue(self.labs.attempt("cors", ["http://localhost:8000"])["ok"])
        blocked = self.labs.attempt("cors", ["https://localhost.evil.example"])
        self.assertTrue(blocked["ok"])
        self.assertEqual(blocked["details"]["control_status"], 403)
        self.assertEqual(ALLOWED_ORIGINS, {
            "http://127.0.0.1:8000", "http://localhost:8000", "capacitor://localhost"
        })

    def test_mass_assignment_rejects_protected_fields(self) -> None:
        denied = self.labs.attempt("mass", ['{"display_name":"Student","role":"admin"}'])
        allowed = self.labs.attempt("mass", ['{"display_name":"Student"}'])
        self.assertTrue(denied["ok"])
        self.assertEqual(denied["details"]["control_status"], 403)
        self.assertIn("role", denied["details"]["rejected_fields"])
        self.assertTrue(allowed["ok"])

    def test_idor_style_lookup_enforces_record_ownership(self) -> None:
        self.assertTrue(self.labs.attempt("idor", ["1001"])["ok"])
        denied = self.labs.attempt("idor", ["1002"])
        self.assertTrue(denied["ok"])
        self.assertEqual(denied["details"]["control_status"], 403)

    def test_sql_search_uses_parameters_and_returns_fixture_rows(self) -> None:
        self.assertEqual(self.labs.attempt("sqli", ["Keyboard"])["details"]["products"][0]["name"], "Keyboard")
        self.assertEqual(self.labs.attempt("sqli", ["' OR '1'='1"])["details"]["products"], [])

    def test_comments_are_stored_as_text_and_escaped(self) -> None:
        result = self.labs.attempt("xss", ['<tag attr="value">'])
        self.assertTrue(result["ok"])
        self.assertEqual(result["details"]["display_text"], "&lt;tag attr=&quot;value&quot;&gt;")
        self.assertEqual(result["details"]["render_mode"], "textContent")

    def test_file_access_is_limited_to_known_fixtures(self) -> None:
        self.assertTrue(self.labs.attempt("path", ["guide.txt"])["ok"])
        denied = self.labs.attempt("path", ["not-a-fixture.txt"])
        self.assertTrue(denied["ok"])
        self.assertEqual(denied["details"]["control_status"], 403)

    def test_ssrf_exercise_never_opens_external_connections(self) -> None:
        allowed = self.labs.attempt("ssrf", ["https://docs.nyx.test/guide"])
        denied = self.labs.attempt("ssrf", ["https://example.com/"])
        self.assertTrue(allowed["ok"])
        self.assertTrue(denied["ok"])
        self.assertEqual(denied["details"]["control_status"], 403)
        self.assertIn("لم يُفتح أي اتصال شبكي", allowed["message"])

    def test_jwt_fixture_is_signed_and_rejects_modified_token(self) -> None:
        token = make_demo_jwt()
        self.assertTrue(self.labs.attempt("jwt", [token])["ok"])
        self.assertFalse(self.labs.attempt("jwt", [token + "x"])["ok"])
        self.assertFalse(self.labs.attempt("jwt", ["a.b."])["ok"])

    def test_business_rules_reject_zero_negative_and_over_stock(self) -> None:
        self.assertTrue(self.labs.attempt("logic", ["1"])["ok"])
        self.assertTrue(self.labs.attempt("logic", ["0"])["ok"])
        self.assertTrue(self.labs.attempt("logic", ["-1"])["ok"])
        self.assertTrue(self.labs.attempt("logic", ["6"])["ok"])

    def test_race_lab_accepts_exactly_one_concurrent_claim(self) -> None:
        result = self.labs.attempt("race", [])
        self.assertTrue(result["ok"])
        self.assertEqual(result["details"]["accepted"], 1)
        self.assertEqual(result["details"]["blocked"], 19)

    def test_report_requires_all_sections_and_persists_valid_report(self) -> None:
        missing = self.labs.attempt("report", ["short", "", "", ""])
        valid = self.labs.attempt("report", [
            "IDOR in invoice access",
            "Signed in as student and opened own invoice",
            "Potential unauthorized invoice disclosure",
            "Verify owner id in every server request",
        ])
        self.assertEqual(missing["status"], 422)
        self.assertEqual(valid["status"], 201)


if __name__ == "__main__":
    unittest.main()

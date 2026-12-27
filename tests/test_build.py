from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import build  # noqa: E402


class BuildPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.steps = build.build_steps()

    def test_expected_curriculum_inventory(self) -> None:
        self.assertEqual(len(self.steps), 132)
        self.assertEqual(sum("lab" in step for step in self.steps), 12)
        self.assertEqual(sum(len(step.get("quiz", [])) for step in self.steps), 194)


    def test_nine_track_assessments_add_twenty_seven_scenario_questions(self) -> None:
        expected = {
            "assessment_linux", "assessment_bash", "assessment_html", "assessment_css",
            "assessment_javascript", "assessment_python", "assessment_c",
            "assessment_tools", "assessment_vulnerabilities",
        }
        assessments = [step for step in self.steps if step["id"] in expected]
        self.assertEqual({step["id"] for step in assessments}, expected)
        self.assertEqual(sum(len(step["quiz"]) for step in assessments), 27)
        self.assertTrue(all(len(step["quiz"]) == 3 and step["tasks"] for step in assessments))

    def test_correct_answer_positions_are_balanced_by_option_count(self) -> None:
        positions: dict[int, dict[int, int]] = {}
        for step in self.steps:
            for question in step.get("quiz", []):
                option_count, answer = len(question[1]), question[2]
                counts = positions.setdefault(option_count, {})
                counts[answer] = counts.get(answer, 0) + 1

        for option_count, counts in positions.items():
            position_counts = [counts.get(index, 0) for index in range(option_count)]
            self.assertLessEqual(max(position_counts) - min(position_counts), 1)

    def test_css_course_contains_eight_ordered_lessons(self) -> None:
        css_steps = [
            step for step in self.steps
            if step["track"] == "CSS" and step["id"].startswith("CSS")
        ]
        self.assertEqual([step["id"] for step in css_steps], [f"CSS{number}" for number in range(8)])
        self.assertEqual(sum(len(step["quiz"]) for step in css_steps), 8)
        self.assertTrue(all(step["code"] and len(step["tasks"]) >= 3 for step in css_steps))

    def test_local_runner_and_defensive_lab_service_files_exist(self) -> None:
        runner = ROOT / "runner"
        for filename in ("server.py", "sandbox.py", "labs.py", "Dockerfile", "README.md"):
            with self.subTest(filename=filename):
                self.assertTrue((runner / filename).is_file())
        self.assertTrue((ROOT / "tests" / "test_local_labs.py").is_file())
        self.assertTrue((ROOT / "tests" / "test_runner_server.py").is_file())
        self.assertTrue((ROOT / "tests" / "test_sandbox_docker.py").is_file())

    def test_python_course_parts_are_loaded_in_order(self) -> None:
        python_steps = [
            step for step in self.steps
            if step["track"] == "Python" and step["id"].startswith("py")
        ]
        self.assertEqual(
            [step["id"] for step in python_steps],
            [f"py{number}" for number in range(1, 29)],
        )
        self.assertEqual(sum(len(step["quiz"]) for step in python_steps), 84)

    def test_ci_checks_out_the_pull_request_head_commit(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("git init --object-format=sha256 ."), 5)
        self.assertEqual(workflow.count("git checkout --detach FETCH_HEAD"), 4)
        self.assertNotIn("actions/checkout@v4", workflow)

    def test_ci_uses_current_node_24_compatible_setup_actions(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("actions/setup-python@v7"), 4)
        self.assertEqual(workflow.count("actions/setup-node@v7"), 3)
    def test_step_ids_are_unique_and_non_empty(self) -> None:
        identifiers = [step["id"] for step in self.steps]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertTrue(all(identifier.strip() for identifier in identifiers))

    def test_every_lab_has_a_known_simulator(self) -> None:
        lab_ids = {step["lab"] for step in self.steps if "lab" in step}
        self.assertEqual(lab_ids, build.LAB_IDS)

    def test_every_quiz_answer_is_in_range(self) -> None:
        for step in self.steps:
            for question in step.get("quiz", []):
                prompt, options, answer, explanation = question
                self.assertTrue(prompt.strip())
                self.assertGreaterEqual(len(options), 2)
                self.assertGreaterEqual(answer, 0)
                self.assertLess(answer, len(options))
                self.assertTrue(explanation.strip())

    def test_rendered_html_is_reproducible_and_complete(self) -> None:
        rendered = build.render_html(self.steps)
        self.assertEqual(rendered, build.render_html(self.steps))
        self.assertIn("const STEPS=", rendered)
        self.assertNotIn("/*STEPS*/", rendered)
        self.assertTrue(rendered.rstrip().endswith("</html>"))

    def test_validator_rejects_duplicate_ids(self) -> None:
        duplicate = [dict(self.steps[0]), dict(self.steps[0])]
        with self.assertRaisesRegex(ValueError, "duplicate id"):
            build.validate_steps(duplicate)

    def test_validator_rejects_invalid_quiz_answer(self) -> None:
        invalid = [dict(self.steps[0])]
        invalid[0]["quiz"] = [["Question", ["A", "B"], 2, "Explanation"]]
        with self.assertRaisesRegex(ValueError, "invalid answer index"):
            build.validate_steps(invalid)

    def test_supabase_schema_enforces_per_user_row_access(self) -> None:
        schema = (ROOT / "supabase" / "schema.sql").read_text(encoding="utf-8")
        self.assertIn("enable row level security", schema.lower())
        self.assertIn("auth.uid() = user_id", schema)
        self.assertIn("revoke all on table public.progress from anon, authenticated", schema.lower())
        self.assertNotIn("grant delete", schema.lower())

    def test_electron_window_disables_node_integration(self) -> None:
        main_process = (ROOT / "main.js").read_text(encoding="utf-8")
        self.assertIn("nodeIntegration: false", main_process)
        self.assertIn("contextIsolation: true", main_process)
        self.assertIn("sandbox: true", main_process)


if __name__ == "__main__":
    unittest.main()

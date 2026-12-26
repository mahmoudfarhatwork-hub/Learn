from __future__ import annotations

import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import build  # noqa: E402


def python_lesson_code(lesson_id: int) -> str:
    for lesson in build.load_python_course():
        if lesson["id"] == lesson_id:
            return lesson["code"]
    raise AssertionError(f"Python lesson {lesson_id} was not found")


class PythonLessonExampleTests(unittest.TestCase):
    def test_revised_python_examples_compile(self) -> None:
        for lesson_id in (16, 18, 24, 26):
            with self.subTest(lesson_id=lesson_id):
                compile(python_lesson_code(lesson_id), f"python-lesson-{lesson_id}", "exec")

    def test_http_example_uses_a_loopback_server_and_returns_json(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exec(compile(python_lesson_code(16), "python-lesson-16", "exec"), {"__name__": "__main__"})
        self.assertIn("'message': 'hello'", output.getvalue())
        self.assertIn("'items': [1, 2, 3]", output.getvalue())

    def test_sqlite_example_is_idempotent_across_repeated_runs(self) -> None:
        previous_directory = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                code = compile(python_lesson_code(18), "python-lesson-18", "exec")
                with contextlib.redirect_stdout(io.StringIO()):
                    exec(code, {"__name__": "__main__"})
                    exec(code, {"__name__": "__main__"})
                with sqlite3.connect("students_idempotent.db") as connection:
                    rows = connection.execute(
                        "SELECT name FROM students WHERE name = ?", ("Mahmoud",)
                    ).fetchall()
                self.assertEqual(rows, [("Mahmoud",)])
            finally:
                os.chdir(previous_directory)

    def test_map_example_validates_bounds_and_maps_canvas_edges(self) -> None:
        namespace: dict[str, object] = {}
        exec(compile(python_lesson_code(26), "python-lesson-26", "exec"), namespace)
        map_to_canvas = namespace["map_to_canvas"]
        self.assertEqual(map_to_canvas(32.0, 29.0, 29.0, 32.0, 29.0, 32.0, 600, 400), (0.0, 0.0))
        self.assertEqual(map_to_canvas(29.0, 32.0, 29.0, 32.0, 29.0, 32.0, 600, 400), (599.0, 399.0))
        self.assertEqual(map_to_canvas(30.5, 30.5, 29.0, 32.0, 29.0, 32.0, 600, 400), (299.5, 199.5))
        with self.assertRaises(ValueError):
            map_to_canvas(30.0, 30.0, 29.0, 29.0, 29.0, 32.0, 600, 400)
        with self.assertRaises(ValueError):
            map_to_canvas(33.0, 30.0, 29.0, 32.0, 29.0, 32.0, 600, 400)
        with self.assertRaises(ValueError):
            map_to_canvas(30.0, 30.0, 29.0, 32.0, 29.0, 32.0, 1, 400)


if __name__ == "__main__":
    unittest.main()

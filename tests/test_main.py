"""Тесты дневника тренировок.

Запуск из папки p1:
    python -m unittest discover -s tests -v
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import main as cli  # noqa: E402
import storage  # noqa: E402
import workout  # noqa: E402


def run_cli(*args):
    """Вызывает CLI и перехватывает вывод."""
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


class ParseDateTests(unittest.TestCase):
    def test_valid_date(self):
        self.assertEqual(workout.parse_date("2026-11-06"), "2026-11-06")

    def test_leap_day(self):
        self.assertEqual(workout.parse_date("2024-02-29"), "2024-02-29")

    def test_non_leap_day(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_date("2023-02-29")

    def test_wrong_separator(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_date("06.11.2026")

    def test_compact_format_rejected(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_date("20261106")

    def test_future_date_allowed(self):
        self.assertEqual(workout.parse_date("2999-01-01"), "2999-01-01")


class ValidateNameTests(unittest.TestCase):
    def test_normalizes_spaces(self):
        self.assertEqual(workout.validate_name("  Жим   лёжа "), "Жим лёжа")

    def test_empty(self):
        with self.assertRaises(workout.ValidationError):
            workout.validate_name("")

    def test_only_spaces(self):
        with self.assertRaises(workout.ValidationError):
            workout.validate_name("   ")

    def test_too_long(self):
        with self.assertRaises(workout.ValidationError):
            workout.validate_name("Ж" * 61)


class ParseRepsTests(unittest.TestCase):
    def test_single_number(self):
        self.assertEqual(workout.parse_reps("10"), [10])

    def test_list(self):
        self.assertEqual(workout.parse_reps("10,8,8"), [10, 8, 8])

    def test_spaces_around_values(self):
        self.assertEqual(workout.parse_reps(" 10 , 8 "), [10, 8])

    def test_single_number_with_sets(self):
        self.assertEqual(workout.parse_reps("8", sets=3), [8, 8, 8])

    def test_sets_mismatch(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps("10,8", sets=3)

    def test_empty(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps("")

    def test_trailing_comma(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps("10,8,")

    def test_not_a_number(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps("десять")

    def test_fraction_rejected(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps("10.5")

    def test_zero_rejected(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps("0")

    def test_too_many_reps(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps("101")

    def test_too_many_sets(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_reps(",".join(["10"] * 21))


class ParseSetsAndWeightTests(unittest.TestCase):
    def test_sets_none(self):
        self.assertIsNone(workout.parse_sets(None))

    def test_sets_valid(self):
        self.assertEqual(workout.parse_sets("3"), 3)

    def test_sets_zero(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_sets("0")

    def test_sets_too_many(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_sets("21")

    def test_weight_default(self):
        self.assertEqual(workout.parse_weight(None), 0)

    def test_weight_valid(self):
        self.assertEqual(workout.parse_weight("60"), 60)

    def test_weight_boundaries(self):
        self.assertEqual(workout.parse_weight("0"), 0)
        self.assertEqual(workout.parse_weight("500"), 500)

    def test_weight_negative(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_weight("-1")

    def test_weight_too_large(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_weight("501")

    def test_weight_fraction_rejected(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_weight("62.5")

    def test_weight_not_a_number(self):
        with self.assertRaises(workout.ValidationError):
            workout.parse_weight("много")


class AddExerciseTests(unittest.TestCase):
    def test_adds_new_exercise(self):
        day = workout.new_workout("2026-11-06")
        workout.add_exercise(day, "Жим лёжа", [10, 8], 60)
        self.assertEqual(len(day["exercises"]), 1)
        self.assertEqual(day["exercises"][0]["sets"], [
            {"reps": 10, "weight": 60},
            {"reps": 8, "weight": 60},
        ])

    def test_merges_same_exercise_case_insensitive(self):
        day = workout.new_workout("2026-11-06")
        workout.add_exercise(day, "Жим лёжа", [10], 60)
        workout.add_exercise(day, "жим лёжа", [8], 65)
        self.assertEqual(len(day["exercises"]), 1)
        self.assertEqual(len(day["exercises"][0]["sets"]), 2)

    def test_different_exercises_are_separate(self):
        day = workout.new_workout("2026-11-06")
        workout.add_exercise(day, "Жим", [10], 60)
        workout.add_exercise(day, "Присед", [5], 100)
        self.assertEqual(len(day["exercises"]), 2)

    def test_set_limit_on_merge(self):
        day = workout.new_workout("2026-11-06")
        workout.add_exercise(day, "Жим", [10] * 15, 60)
        with self.assertRaises(workout.ValidationError):
            workout.add_exercise(day, "Жим", [10] * 6, 60)
        # неудачная попытка не должна менять тренировку
        self.assertEqual(len(day["exercises"][0]["sets"]), 15)


class SummarizeTests(unittest.TestCase):
    def test_totals_and_tonnage(self):
        day = workout.new_workout("2026-11-06")
        workout.add_exercise(day, "Жим лёжа", [10, 8], 60)
        workout.add_exercise(day, "Подтягивания", [8, 8, 8], 0)
        summary = workout.summarize(day)
        self.assertEqual(summary["exercises"], 2)
        self.assertEqual(summary["sets"], 5)
        self.assertEqual(summary["reps"], 42)
        self.assertEqual(summary["tonnage"], 1080)

    def test_weight_is_none_when_sets_differ(self):
        day = workout.new_workout("2026-11-06")
        workout.add_exercise(day, "Жим", [10], 60)
        workout.add_exercise(day, "Жим", [8], 50)
        summary = workout.summarize(day)
        self.assertIsNone(summary["items"][0]["weight"])
        self.assertEqual(summary["items"][0]["tonnage"], 1000)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.file = Path(self.temp.name) / "workouts.json"

    def tearDown(self):
        self.temp.cleanup()

    def _journal(self, reps=10, weight=60):
        return {
            "workouts": [
                {
                    "date": "2026-11-06",
                    "exercises": [
                        {"name": "Жим лёжа", "sets": [{"reps": reps, "weight": weight}]}
                    ],
                }
            ]
        }

    def test_missing_file_is_empty_journal(self):
        self.assertEqual(storage.load(self.file), {"workouts": []})

    def test_round_trip(self):
        data = self._journal()
        storage.save(self.file, data)
        self.assertEqual(storage.load(self.file), data)

    def test_saved_file_is_utf8_json(self):
        storage.save(self.file, self._journal())
        text = self.file.read_text(encoding="utf-8")
        self.assertIn("Жим лёжа", text)
        self.assertEqual(json.loads(text)["workouts"][0]["date"], "2026-11-06")

    def test_empty_file_is_error(self):
        self.file.write_text("", encoding="utf-8")
        with self.assertRaises(storage.StorageError):
            storage.load(self.file)

    def test_broken_json_is_error(self):
        self.file.write_text("{не json", encoding="utf-8")
        with self.assertRaises(storage.StorageError):
            storage.load(self.file)

    def test_wrong_structure_is_error(self):
        self.file.write_text('{"workouts": {}}', encoding="utf-8")
        with self.assertRaises(storage.StorageError):
            storage.load(self.file)

    def test_bad_date_is_error(self):
        data = self._journal()
        data["workouts"][0]["date"] = "06.11.2026"
        self.file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(storage.StorageError):
            storage.load(self.file)

    def test_duplicate_dates_are_error(self):
        data = self._journal()
        data["workouts"].append(data["workouts"][0])
        self.file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(storage.StorageError):
            storage.load(self.file)

    def test_bool_reps_are_error(self):
        data = self._journal()
        data["workouts"][0]["exercises"][0]["sets"][0]["reps"] = True
        self.file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(storage.StorageError):
            storage.load(self.file)

    def test_save_rejects_invalid_data(self):
        with self.assertRaises(storage.StorageError):
            storage.save(self.file, self._journal(reps=0))
        self.assertFalse(self.file.exists())


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.file = str(Path(self.temp.name) / "workouts.json")
        self.day = "2026-11-06"

    def tearDown(self):
        self.temp.cleanup()

    def add(self, *extra, exercise="Жим лёжа", reps="10,8", day=None, file=None):
        return run_cli(
            "add",
            "--exercise", exercise,
            "--reps", reps,
            "--date", day or self.day,
            "--file", file or self.file,
            *extra,
        )

    def test_add_then_list(self):
        code, out, _ = self.add("--weight", "60")
        self.assertEqual(code, 0)
        self.assertIn("Добавлено", out)

        code, out, _ = run_cli("list", "--date", self.day, "--file", self.file)
        self.assertEqual(code, 0)
        self.assertIn("Жим лёжа", out)
        self.assertIn("10, 8", out)
        self.assertIn("60 кг", out)

    def test_add_merges_exercise(self):
        self.add("--weight", "60")
        code, out, _ = self.add("--weight", "60", reps="5")
        self.assertEqual(code, 0)
        self.assertIn("Дополнено", out)

        data = storage.load(self.file)
        self.assertEqual(len(data["workouts"][0]["exercises"]), 1)
        self.assertEqual(len(data["workouts"][0]["exercises"][0]["sets"]), 3)

    def test_add_with_sets(self):
        code, _, _ = self.add("--sets", "3", reps="8")
        self.assertEqual(code, 0)
        data = storage.load(self.file)
        sets = data["workouts"][0]["exercises"][0]["sets"]
        self.assertEqual([item["reps"] for item in sets], [8, 8, 8])

    def test_stats_totals(self):
        self.add("--weight", "60")
        run_cli(
            "add", "--exercise", "Подтягивания", "--sets", "3", "--reps", "8",
            "--date", self.day, "--file", self.file,
        )
        code, out, _ = run_cli("stats", "--date", self.day, "--file", self.file)
        self.assertEqual(code, 0)
        self.assertIn("Упражнений: 2", out)
        self.assertIn("Подходов: 5", out)
        self.assertIn("Повторов: 42", out)
        self.assertIn("Тоннаж: 1080 кг", out)

    def test_future_date_is_allowed(self):
        code, _, _ = self.add(day="2999-01-01")
        self.assertEqual(code, 0)

    def test_invalid_reps_returns_2_and_keeps_file(self):
        self.add("--weight", "60")
        before = Path(self.file).read_text(encoding="utf-8")

        code, _, err = self.add("--weight", "60", reps="0")
        self.assertEqual(code, 2)
        self.assertIn("Ошибка ввода", err)
        self.assertEqual(Path(self.file).read_text(encoding="utf-8"), before)

    def test_invalid_input_does_not_create_file(self):
        code, _, err = self.add(reps="десять")
        self.assertEqual(code, 2)
        self.assertIn("Ошибка ввода", err)
        self.assertFalse(Path(self.file).exists())

    def test_sets_mismatch_returns_2(self):
        code, _, err = self.add("--sets", "3", reps="10,8")
        self.assertEqual(code, 2)
        self.assertIn("числом подходов (3)", err)

    def test_bad_date_returns_2(self):
        code, _, err = self.add(day="06.11.2026")
        self.assertEqual(code, 2)
        self.assertIn("ГГГГ-ММ-ДД", err)

    def test_empty_day_messages(self):
        code, out, _ = run_cli("list", "--date", self.day, "--file", self.file)
        self.assertEqual(code, 0)
        self.assertIn("тренировок нет", out)

        code, out, _ = run_cli("stats", "--date", self.day, "--file", self.file)
        self.assertEqual(code, 0)
        self.assertIn("записей нет", out)

    def test_broken_file_returns_2(self):
        Path(self.file).write_text("{ошибка", encoding="utf-8")
        code, _, err = run_cli("list", "--date", self.day, "--file", self.file)
        self.assertEqual(code, 2)
        self.assertIn("некорректный JSON", err)


class ProcessTests(unittest.TestCase):
    def test_cli_works_when_output_is_redirected(self):
        """Регрессия: при выводе в пайп Windows брал cp1251 и падал на символе «×»."""
        with tempfile.TemporaryDirectory() as tmp:
            file = str(Path(tmp) / "workouts.json")
            env = dict(os.environ, PYTHONIOENCODING="cp1251")
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "src" / "main.py"),
                    "add",
                    "--exercise", "Жим лёжа",
                    "--reps", "10,8",
                    "--weight", "60",
                    "--date", "2026-11-06",
                    "--file", file,
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Жим лёжа", result.stdout)


if __name__ == "__main__":
    unittest.main()

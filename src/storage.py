"""Хранение журнала тренировок в JSON.

Хранилище отвечает только за файл: читает, проверяет структуру и записывает
атомарно. Правила предметной области живут в workout.py.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import date as _date
from pathlib import Path

DEFAULT_FILE = "workouts.json"

MAX_SETS = 20
MAX_REPS = 100
MAX_WEIGHT = 500

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class StorageError(Exception):
    """Файл не удалось прочитать, разобрать или записать."""


def empty_journal() -> dict:
    """Пустой журнал — то, что видит пользователь при первом запуске."""
    return {"workouts": []}


def _fail(path: Path, reason: str) -> None:
    raise StorageError(f"файл «{path}» не похож на журнал тренировок: {reason}")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_journal(data: object, path: Path) -> None:
    """Проверяет структуру загруженного JSON до работы с ним."""
    if not isinstance(data, dict) or not isinstance(data.get("workouts"), list):
        _fail(path, "ожидался объект с массивом workouts")

    seen_dates: set[str] = set()
    for day in data["workouts"]:
        if not isinstance(day, dict):
            _fail(path, "тренировка должна быть объектом")
        day_text = day.get("date")
        if not isinstance(day_text, str):
            _fail(path, "у тренировки нет строкового поля date")
        try:
            if not _DATE_RE.fullmatch(day_text):
                raise ValueError
            day_text = _date.fromisoformat(day_text).isoformat()
        except ValueError:
            _fail(path, f"дата «{day.get('date')}» не в формате ГГГГ-ММ-ДД")
        if day_text in seen_dates:
            _fail(path, f"дата {day_text} встречается дважды")
        seen_dates.add(day_text)

        exercises = day.get("exercises")
        if not isinstance(exercises, list):
            _fail(path, f"у тренировки {day_text} нет массива exercises")

        for exercise in exercises:
            if not isinstance(exercise, dict):
                _fail(path, f"в тренировке {day_text} упражнение должно быть объектом")
            name = exercise.get("name")
            if not isinstance(name, str) or not name.strip():
                _fail(path, f"в тренировке {day_text} у упражнения нет названия")
            sets = exercise.get("sets")
            if not isinstance(sets, list) or not sets:
                _fail(path, f"у упражнения «{name}» нет подходов")
            if len(sets) > MAX_SETS:
                _fail(path, f"у упражнения «{name}» больше {MAX_SETS} подходов")
            for item in sets:
                if not isinstance(item, dict):
                    _fail(path, f"у упражнения «{name}» подход должен быть объектом")
                reps = item.get("reps")
                weight = item.get("weight")
                if not _is_int(reps) or not 1 <= reps <= MAX_REPS:
                    _fail(path, f"у упражнения «{name}» некорректные повторы: {reps!r}")
                if not _is_int(weight) or not 0 <= weight <= MAX_WEIGHT:
                    _fail(path, f"у упражнения «{name}» некорректный вес: {weight!r}")


def load(path: str | os.PathLike[str]) -> dict:
    """Читает журнал. Если файла нет — возвращает пустой журнал."""
    file = Path(path)
    if not file.exists():
        return empty_journal()
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise StorageError(
            f"не удалось прочитать «{file}»: {exc.strerror or exc}"
        ) from exc

    if not text.strip():
        raise StorageError(
            f"файл «{file}» пустой — удалите его или восстановите корректный JSON"
        )
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StorageError(
            f"файл «{file}» содержит некорректный JSON (строка {exc.lineno}, колонка {exc.colno})"
        ) from exc

    validate_journal(data, file)
    return data


def save(path: str | os.PathLike[str], data: dict) -> None:
    """Записывает журнал атомарно: сначала во временный файл, затем подмена.

    Так при сбое посреди записи старый журнал остаётся целым.
    """
    file = Path(path)
    validate_journal(data, file)

    directory = file.parent if str(file.parent) else Path(".")
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StorageError(
            f"не удалось создать папку «{directory}»: {exc.strerror or exc}"
        ) from exc

    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    temp_name = None
    try:
        descriptor, temp_name = tempfile.mkstemp(
            prefix=file.name + ".", suffix=".tmp", dir=directory
        )
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as temp:
            temp.write(text)
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temp_name, file)
        temp_name = None
    except OSError as exc:
        raise StorageError(
            f"не удалось записать «{file}»: {exc.strerror or exc}"
        ) from exc
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass

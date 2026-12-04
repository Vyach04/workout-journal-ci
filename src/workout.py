"""Чистая логика дневника тренировок: проверка ввода и подсчёты.

Модуль не читает файлы и ничего не печатает. Благодаря этому его можно
тестировать без подмены ввода-вывода, а CLI и хранилище остаются тонкими.
"""

from __future__ import annotations

import re
from datetime import date as _date

MIN_SETS = 1
MAX_SETS = 20
MIN_REPS = 1
MAX_REPS = 100
MIN_WEIGHT = 0
MAX_WEIGHT = 500
MAX_NAME_LENGTH = 60

_INT_RE = re.compile(r"[+-]?\d+")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class ValidationError(ValueError):
    """Некорректный ввод пользователя."""


def parse_date(text: str) -> str:
    """Проверяет дату в формате ГГГГ-ММ-ДД и возвращает её в том же виде."""
    if not isinstance(text, str) or not _DATE_RE.fullmatch(text):
        raise ValidationError(
            f"дата «{text}» должна быть в формате ГГГГ-ММ-ДД, например 2026-11-06"
        )
    try:
        parsed = _date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValidationError(
            f"дата «{text}» должна быть в формате ГГГГ-ММ-ДД, например 2026-11-06"
        ) from None
    return parsed.isoformat()


def validate_name(raw: str) -> str:
    """Нормализует название упражнения и проверяет длину."""
    name = " ".join(str(raw or "").split())
    if not name:
        raise ValidationError("упражнение: название не может быть пустым")
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(
            f"упражнение: название длиннее {MAX_NAME_LENGTH} символов"
        )
    return name


def _parse_int(raw: str, field: str, minimum: int, maximum: int) -> int:
    text = str(raw).strip()
    if not _INT_RE.fullmatch(text):
        raise ValidationError(f"{field}: нужно целое число, получено «{raw}»")
    value = int(text)
    if value < minimum or value > maximum:
        raise ValidationError(
            f"{field}: допустимо от {minimum} до {maximum}, получено {value}"
        )
    return value


def parse_sets(raw: str | None) -> int | None:
    """Разбирает необязательный флаг --sets."""
    if raw is None:
        return None
    return _parse_int(raw, "подходы", MIN_SETS, MAX_SETS)


def parse_reps(raw: str, sets: int | None = None) -> list[int]:
    """Разбирает --reps: «10,8,8» или одно число при заданном --sets."""
    text = str(raw or "").strip()
    if not text:
        raise ValidationError("повторы: укажите число, например 10 или 10,8,8")

    parts = [part.strip() for part in text.split(",")]
    if any(not part for part in parts):
        raise ValidationError(
            "повторы: пустое значение в списке — нужны числа через запятую"
        )
    if len(parts) > MAX_SETS:
        raise ValidationError(f"повторы: не больше {MAX_SETS} подходов")

    reps = [_parse_int(part, "повторы", MIN_REPS, MAX_REPS) for part in parts]

    if sets is not None:
        if len(reps) == 1:
            reps = reps * sets
        elif len(reps) != sets:
            raise ValidationError(
                f"повторы: количество значений ({len(reps)}) не совпадает "
                f"с числом подходов ({sets})"
            )
    return reps


def parse_weight(raw: str | None) -> int:
    """Разбирает --weight. Если вес не указан, считается равным нулю."""
    if raw is None:
        return 0
    return _parse_int(raw, "вес", MIN_WEIGHT, MAX_WEIGHT)


def new_workout(day: str) -> dict:
    """Создаёт пустую тренировку на дату."""
    return {"date": day, "exercises": []}


def find_workout(data: dict, day: str) -> dict | None:
    """Находит тренировку на дату или возвращает None."""
    for workout in data.get("workouts", []):
        if workout.get("date") == day:
            return workout
    return None


def add_exercise(workout: dict, name: str, reps: list[int], weight: int) -> dict:
    """Добавляет подходы; упражнение с таким же названием дополняется.

    Названия сравниваются без учёта регистра: «Жим» и «жим» — одно упражнение.
    Изменения применяются только после успешной проверки лимита подходов.
    """
    new_sets = [{"reps": count, "weight": weight} for count in reps]
    key = name.casefold()

    for exercise in workout["exercises"]:
        if exercise["name"].casefold() != key:
            continue
        if len(exercise["sets"]) + len(new_sets) > MAX_SETS:
            raise ValidationError(
                f"упражнение «{exercise['name']}»: больше {MAX_SETS} подходов за тренировку"
            )
        exercise["sets"].extend(new_sets)
        return exercise

    if len(new_sets) > MAX_SETS:
        raise ValidationError(f"упражнение «{name}»: больше {MAX_SETS} подходов за тренировку")

    exercise = {"name": name, "sets": new_sets}
    workout["exercises"].append(exercise)
    return exercise


def set_tonnage(item: dict) -> int:
    """Тоннаж одного подхода: повторы × вес."""
    return item["reps"] * item["weight"]


def summarize(workout: dict) -> dict:
    """Считает итоги тренировки для команды stats."""
    items = []
    total_sets = 0
    total_reps = 0
    total_tonnage = 0

    for exercise in workout.get("exercises", []):
        sets = exercise.get("sets", [])
        reps = sum(item["reps"] for item in sets)
        tonnage = sum(set_tonnage(item) for item in sets)
        weights = {item["weight"] for item in sets}

        items.append(
            {
                "name": exercise["name"],
                "sets": len(sets),
                "reps": reps,
                "tonnage": tonnage,
                "weight": next(iter(weights)) if len(weights) == 1 else None,
            }
        )
        total_sets += len(sets)
        total_reps += reps
        total_tonnage += tonnage

    return {
        "date": workout.get("date"),
        "exercises": len(items),
        "sets": total_sets,
        "reps": total_reps,
        "tonnage": total_tonnage,
        "items": items,
    }

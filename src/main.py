"""CLI дневника тренировок.

Примеры:
    python src/main.py add --exercise "Жим лёжа" --reps 10,8,8 --weight 60
    python src/main.py list
    python src/main.py stats --date 2026-11-06
"""

from __future__ import annotations

import argparse
import sys
from datetime import date as _date

import storage
from workout import (
    ValidationError,
    add_exercise,
    find_workout,
    new_workout,
    parse_date,
    parse_reps,
    parse_sets,
    parse_weight,
    summarize,
    validate_name,
)

DATE_HELP = "дата тренировки в формате ГГГГ-ММ-ДД (по умолчанию сегодня)"
FILE_HELP = f"файл журнала (по умолчанию {storage.DEFAULT_FILE})"


def today_iso() -> str:
    return _date.today().isoformat()


def _configure_output() -> None:
    """Пишет вывод в UTF-8, чтобы кириллица и «×» не падали при перенаправлении.

    На Windows при выводе в файл или пайп Python берёт кодировку локали
    (например, cp1251), где нет некоторых символов.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="workout-journal",
        description="Дневник тренировок: упражнения, подходы, повторы и вес.",
    )
    commands = parser.add_subparsers(
        dest="command", required=True, metavar="КОМАНДА"
    )

    def add_common(name: str, help_text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help_text, description=help_text)
        command.add_argument("--file", default=storage.DEFAULT_FILE, metavar="ПУТЬ", help=FILE_HELP)
        command.add_argument("--date", default=None, metavar="ГГГГ-ММ-ДД", help=DATE_HELP)
        return command

    add = add_common("add", "добавить упражнение в тренировку за день")
    add.add_argument("--exercise", "-e", required=True, metavar="НАЗВАНИЕ", help="название упражнения")
    add.add_argument("--reps", "-r", required=True, metavar="ПОВТОРЫ", help="повторы: «10,8,8» или одно число")
    add.add_argument("--sets", "-s", default=None, metavar="N", help="подходов (если повторы заданы одним числом)")
    add.add_argument("--weight", "-w", default=None, metavar="КГ", help="вес в кг, целое число (по умолчанию 0)")
    add.set_defaults(handler=cmd_add)

    list_command = add_common("list", "показать тренировку за день")
    list_command.set_defaults(handler=cmd_list)

    stats = add_common("stats", "показать итоги тренировки за день")
    stats.set_defaults(handler=cmd_stats)

    return parser


def render_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    """Собирает простую текстовую таблицу без внешних зависимостей."""
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def line(cells: tuple[str, ...]) -> str:
        parts = []
        for index, cell in enumerate(cells):
            parts.append(cell.ljust(widths[index]) if index == 0 else cell.rjust(widths[index]))
        return "  ".join(parts).rstrip()

    lines = [line(headers), "  ".join("-" * width for width in widths)]
    lines.extend(line(row) for row in rows)
    return "\n".join(lines)


def _weight_text(weight: int) -> str:
    return f"{weight} кг" if weight else "—"


def _tonnage_text(tonnage: int) -> str:
    return f"{tonnage} кг" if tonnage else "—"


def cmd_add(args: argparse.Namespace) -> int:
    day = parse_date(args.date or today_iso())
    name = validate_name(args.exercise)
    sets = parse_sets(args.sets)
    reps = parse_reps(args.reps, sets)
    weight = parse_weight(args.weight)

    data = storage.load(args.file)
    workout = find_workout(data, day)
    merged = workout is not None and any(
        exercise["name"].casefold() == name.casefold() for exercise in workout["exercises"]
    )
    if workout is None:
        workout = new_workout(day)
        data["workouts"].append(workout)

    add_exercise(workout, name, reps, weight)
    data["workouts"].sort(key=lambda item: item["date"])
    storage.save(args.file, data)

    verb = "Дополнено" if merged else "Добавлено"
    reps_text = ", ".join(str(count) for count in reps)
    weight_text = f" × {weight} кг" if weight else " (без веса)"
    print(f"{verb}: {name} — {reps_text}{weight_text}. Дата: {day}.")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    day = parse_date(args.date or today_iso())
    workout = find_workout(storage.load(args.file), day)
    if workout is None or not workout["exercises"]:
        print(f"За {day} тренировок нет.")
        return 0

    rows = []
    for exercise in workout["exercises"]:
        sets = exercise["sets"]
        weights = {item["weight"] for item in sets}
        weight_text = _weight_text(next(iter(weights))) if len(weights) == 1 else "разный"
        tonnage = sum(item["reps"] * item["weight"] for item in sets)
        rows.append(
            (
                exercise["name"],
                str(len(sets)),
                ", ".join(str(item["reps"]) for item in sets),
                weight_text,
                _tonnage_text(tonnage),
            )
        )

    print(f"Тренировка за {day}")
    print(render_table(("Упражнение", "Подходы", "Повторы", "Вес", "Тоннаж"), rows))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    day = parse_date(args.date or today_iso())
    workout = find_workout(storage.load(args.file), day)
    if workout is None or not workout["exercises"]:
        print(f"За {day} записей нет.")
        return 0

    summary = summarize(workout)
    print(f"Статистика за {day}")
    print(f"Упражнений: {summary['exercises']}")
    print(f"Подходов: {summary['sets']}")
    print(f"Повторов: {summary['reps']}")
    print(f"Тоннаж: {summary['tonnage']} кг")
    print()

    rows = [
        (
            item["name"],
            str(item["sets"]),
            str(item["reps"]),
            _tonnage_text(item["tonnage"]),
        )
        for item in summary["items"]
    ]
    print(render_table(("Упражнение", "Подходы", "Повторов", "Тоннаж"), rows))
    return 0


def main(argv: list[str] | None = None) -> int:
    _configure_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ValidationError as exc:
        print(f"Ошибка ввода: {exc}", file=sys.stderr)
        return 2
    except storage.StorageError as exc:
        print(f"Ошибка данных: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Перевіряє комплект файлів і якість даних перед здачею проєкту."""

import json
import os
import re
import sys
from datetime import datetime


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT_DIR, "data")
RELEASE_DIR = os.path.join(ROOT_DIR, "Release")
SCREENSHOTS_DIR = os.path.join(ROOT_DIR, "screenshots")
RATE_FILE_RE = re.compile(r"rates_(\d{4}-\d{2}-\d{2})\.json\Z")
REQUIRED_FILES = (
    "Архітектура.txt",
    "схема.png",
    "Дані.txt",
    "main.py",
    "gui.py",
    "Інструкція.txt",
    os.path.join("Release", "mac", "calc"),
    os.path.join("Release", "win", "calc.exe"),
)
ALLOWED_RELEASE_FILES = {
    os.path.join("mac", "calc"),
    os.path.join("win", "calc.exe"),
}
MIN_DATA_FILES = 8
MIN_RECORDS = 30


def _report(label: str, passed: bool, details: str = "") -> bool:
    """Друкує результат окремої перевірки українською."""
    status = "Є" if passed else "Немає"
    suffix = f" — {details}" if details else ""
    print(f"{status}: {label}{suffix}")
    return passed


def _check_required_files() -> bool:
    """Перевіряє наявність основних матеріалів і збірок."""
    passed = True
    for relative_path in REQUIRED_FILES:
        path = os.path.join(ROOT_DIR, relative_path)
        exists = os.path.isfile(path)
        if not _report(relative_path.replace(os.sep, "/"), exists):
            passed = False
    return passed


def _check_screenshots() -> bool:
    """Перевіряє, що у screenshots/ є від чотирьох до п'яти PNG."""
    try:
        names = os.listdir(SCREENSHOTS_DIR)
    except OSError:
        names = []
    png_files = [
        name
        for name in names
        if name.lower().endswith(".png")
        and os.path.isfile(os.path.join(SCREENSHOTS_DIR, name))
    ]
    passed = 4 <= len(png_files) <= 5
    return _report(
        "4–5 PNG-файлів у screenshots/",
        passed,
        f"знайдено {len(png_files)}",
    )


def _check_data_files() -> bool:
    """Перевіряє кількість і структуру робочих файлів курсів."""
    try:
        names = os.listdir(DATA_DIR)
    except OSError:
        names = []

    candidates: list[str] = []
    valid_files: list[str] = []
    invalid_files: list[str] = []
    for name in names:
        match = RATE_FILE_RE.fullmatch(name)
        if not match:
            continue
        try:
            datetime.strptime(match.group(1), "%Y-%m-%d")
        except ValueError:
            continue
        path = os.path.join(DATA_DIR, name)
        if not os.path.isfile(path):
            continue
        candidates.append(name)
        try:
            with open(path, "r", encoding="utf-8") as data_file:
                records = json.load(data_file)
            if (
                not isinstance(records, list)
                or len(records) < MIN_RECORDS
                or any(not isinstance(record, dict) for record in records)
            ):
                raise ValueError(
                    f"очікується JSON-масив щонайменше з {MIN_RECORDS} об'єктів"
                )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
            invalid_files.append(f"{name} ({error})")
        else:
            valid_files.append(name)

    enough_files = len(valid_files) >= MIN_DATA_FILES
    all_files_valid = not invalid_files
    passed = enough_files and all_files_valid
    details = (
        f"коректних {len(valid_files)} з {len(candidates)}, "
        f"потрібно щонайменше {MIN_DATA_FILES}"
    )
    if invalid_files:
        details += "; помилки: " + ", ".join(invalid_files)
    return _report("якість файлів у data/", passed, details)


def _check_release_contents() -> bool:
    """Переконується, що в Release немає сторонніх файлів."""
    if not os.path.isdir(RELEASE_DIR):
        return _report("у Release немає зайвих файлів", False, "папка відсутня")

    unexpected: list[str] = []
    for current_dir, subdirs, filenames in os.walk(RELEASE_DIR):
        subdirs.sort()
        for filename in filenames:
            path = os.path.join(current_dir, filename)
            relative_path = os.path.relpath(path, RELEASE_DIR)
            if relative_path not in ALLOWED_RELEASE_FILES:
                unexpected.append(relative_path.replace(os.sep, "/"))

    if unexpected:
        return _report(
            "у Release немає зайвих файлів",
            False,
            "зайві: " + ", ".join(sorted(unexpected)),
        )
    return _report("у Release немає .pdb та інших зайвих файлів", True)


def main() -> int:
    """Запускає всі перевірки та повертає код завершення."""
    print("Перевірка комплекту проєкту «Курси валют НБУ»")
    checks = [
        _check_required_files(),
        _check_screenshots(),
        _check_data_files(),
        _check_release_contents(),
    ]
    if all(checks):
        print("Підсумок: усі перевірки пройдено.")
        return 0
    print("Підсумок: є помилки, перевірте рядки «Немає».")
    return 1


if __name__ == "__main__":
    sys.exit(main())

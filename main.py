"""Завантаження курсів НБУ, запуск GUI та запис результату в журнал."""

import json
import os
import platform
import re
import ssl
import time
from datetime import date, datetime, timedelta
from urllib.error import URLError
from urllib.request import urlopen


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT_DIR, "data")
LOG_PATH = os.path.join(ROOT_DIR, "log.txt")
SYSTEM_CA_FILE = os.path.join("/etc", "ssl", "cert.pem")
RATE_FILE_RE = re.compile(r"rates_(\d{4}-\d{2}-\d{2})\.json\Z")
REQUIRED_FIELDS = {"r030", "txt", "rate", "cc", "exchangedate"}
HISTORY_DAYS = 14
MIN_HISTORY_FILES = 8
MIN_RECORDS = 30
REQUEST_TIMEOUT = 10
REQUEST_PAUSE = 0.3
RUN_INFO: list[str] = []


def _ssl_context() -> ssl.SSLContext:
    """Створює TLS-контекст із системним сертифікатом macOS за наявності."""
    if platform.system() == "Darwin" and os.path.isfile(SYSTEM_CA_FILE):
        return ssl.create_default_context(cafile=SYSTEM_CA_FILE)
    return ssl.create_default_context()


def _rate_files() -> list[tuple[str, str]]:
    """Повертає файли з коректним іменем у порядку від найновішого."""
    try:
        names = os.listdir(DATA_DIR)
    except FileNotFoundError:
        return []

    files: list[tuple[str, str]] = []
    for name in names:
        match = RATE_FILE_RE.fullmatch(name)
        if not match:
            continue
        date_text = match.group(1)
        try:
            datetime.strptime(date_text, "%Y-%m-%d")
        except ValueError:
            continue
        path = os.path.join(DATA_DIR, name)
        if os.path.isfile(path):
            files.append((date_text, path))
    return sorted(files, key=lambda item: item[0], reverse=True)


def _validate_records(records: object, minimum_records: int = MIN_RECORDS) -> date:
    """Перевіряє структуру масиву НБУ та повертає дату з exchangedate."""
    if not isinstance(records, list):
        raise ValueError("Відповідь має бути JSON-масивом.")
    if len(records) < minimum_records:
        raise ValueError(
            f"У масиві лише {len(records)} записів; потрібно щонайменше "
            f"{minimum_records}."
        )
    if any(not isinstance(item, dict) for item in records):
        raise ValueError("Записи масиву мають бути JSON-об'єктами.")

    exchange_dates: set[date] = set()
    for item in records:
        missing_fields = REQUIRED_FIELDS.difference(item)
        if missing_fields:
            raise ValueError(
                "У записі НБУ бракує полів: " + ", ".join(sorted(missing_fields))
            )
        try:
            exchange_dates.add(
                datetime.strptime(item["exchangedate"], "%d.%m.%Y").date()
            )
        except (TypeError, ValueError) as error:
            raise ValueError(
                "Поле exchangedate має бути у форматі ДД.ММ.РРРР."
            ) from error

    if len(exchange_dates) != 1:
        raise ValueError("Записи масиву містять різні дати exchangedate.")
    return next(iter(exchange_dates))


def _inspect_existing_files() -> tuple[dict[str, str], dict[str, str]]:
    """Розділяє надійні файли та підозрілі файли, не змінюючи їх."""
    valid_files: dict[str, str] = {}
    suspicious_files: dict[str, str] = {}

    for filename_date, path in _rate_files():
        try:
            with open(path, "r", encoding="utf-8") as data_file:
                records = json.load(data_file)
            exchange_date = _validate_records(records)
            if exchange_date.isoformat() != filename_date:
                raise ValueError(
                    "Дата exchangedate не збігається з датою в імені файла."
                )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
            suspicious_files[filename_date] = path
            print(
                f"Підозрілий файл {os.path.basename(path)}: {error}"
            )
            RUN_INFO.append(
                f"Підозрілий файл {os.path.basename(path)}: {error}"
            )
        else:
            valid_files[filename_date] = path

    return valid_files, suspicious_files


def _recent_history_count(valid_files: dict[str, str], today: date) -> int:
    """Рахує коректні файли в межах останніх 14 календарних днів."""
    first_date = today - timedelta(days=HISTORY_DAYS - 1)
    return sum(
        first_date <= date.fromisoformat(date_text) <= today
        for date_text in valid_files
    )


def _fetch_rates(requested_date: date) -> tuple[list[dict[str, object]] | None, str]:
    """Запитує НБУ; порожній масив повертається окремо й не записується."""
    url = (
        "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange"
        f"?json&date={requested_date:%Y%m%d}"
    )
    try:
        with urlopen(url, timeout=REQUEST_TIMEOUT, context=_ssl_context()) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (
        OSError,
        TimeoutError,
        URLError,
        json.JSONDecodeError,
        UnicodeDecodeError,
        ValueError,
    ) as error:
        return None, f"Не вдалося отримати дані за {requested_date}: {error}"

    if not isinstance(payload, list):
        return None, f"НБУ повернув не масив даних за {requested_date}."
    if not payload:
        return [], ""

    try:
        _validate_records(payload)
    except ValueError as error:
        return None, f"Некоректна відповідь НБУ за {requested_date}: {error}"
    return payload, ""


def _remove_suspicious_file(path: str) -> bool:
    """Видаляє підозрілий файл лише після успішної відповіді API."""
    try:
        os.remove(path)
    except FileNotFoundError:
        return True
    except OSError as error:
        message = f"Не вдалося видалити підозрілий файл {path}: {error}"
        print(message)
        RUN_INFO.append(message)
        return False

    message = f"Видалено підозрілий файл: {os.path.basename(path)}."
    print(message)
    RUN_INFO.append(message)
    return True


def _save_downloaded_records(
    requested_date: date,
    records: list[dict[str, object]],
    suspicious_files: dict[str, str],
) -> int:
    """Зберігає масив за датою exchangedate, не перезаписуючи добрі файли."""
    exchange_date = _validate_records(records)
    exchange_date_text = exchange_date.isoformat()
    target_path = os.path.join(DATA_DIR, f"rates_{exchange_date_text}.json")
    requested_date_text = requested_date.isoformat()
    replaced_paths: set[str] = set()

    for date_text in {requested_date_text, exchange_date_text}:
        suspicious_path = suspicious_files.get(date_text)
        if suspicious_path and suspicious_path not in replaced_paths:
            if not _remove_suspicious_file(suspicious_path):
                return 0
            replaced_paths.add(suspicious_path)

    try:
        with open(target_path, "x", encoding="utf-8") as data_file:
            json.dump(records, data_file, ensure_ascii=False, indent=2)
            data_file.write("\n")
    except FileExistsError:
        message = f"Коректний файл {os.path.basename(target_path)} вже є; пропущено."
        print(message)
        RUN_INFO.append(message)
        return 0
    except OSError as error:
        message = f"Не вдалося зберегти {target_path}: {error}"
        print(message)
        RUN_INFO.append(message)
        return 0

    message = (
        f"Завантажено {len(records)} валют за {exchange_date:%Y-%m-%d} "
        f"у {os.path.basename(target_path)}."
    )
    print(message)
    RUN_INFO.append(message)
    return 1


def _refresh_history(
    suspicious_files: dict[str, str],
) -> tuple[int, bool]:
    """Запитує дані за останні 14 днів і виправляє файли з відповідями API."""
    requested_dates = [
        date.today() - timedelta(days=offset)
        for offset in range(HISTORY_DAYS)
    ]
    for date_text in suspicious_files:
        try:
            suspicious_date = date.fromisoformat(date_text)
        except ValueError:
            continue
        if suspicious_date not in requested_dates:
            requested_dates.append(suspicious_date)
    requested_dates = sorted(set(requested_dates), reverse=True)

    downloaded_count = 0
    network_available = False
    for index, requested_date in enumerate(requested_dates):
        print(
            f"Запит НБУ {index + 1}/{len(requested_dates)}: "
            f"{requested_date:%Y-%m-%d}..."
        )
        records, error_message = _fetch_rates(requested_date)
        if error_message:
            print(error_message)
            RUN_INFO.append(error_message)
        elif records is not None:
            network_available = True
            if not records:
                message = f"Порожню відповідь НБУ за {requested_date} пропущено."
                print(message)
                RUN_INFO.append(message)
                suspicious_path = suspicious_files.get(requested_date.isoformat())
                if suspicious_path and _remove_suspicious_file(suspicious_path):
                    suspicious_files.pop(requested_date.isoformat(), None)
            else:
                saved = _save_downloaded_records(
                    requested_date, records, suspicious_files
                )
                downloaded_count += saved
                if saved:
                    exchange_date = datetime.strptime(
                        records[0]["exchangedate"], "%d.%m.%Y"
                    ).date()
                    suspicious_files.pop(exchange_date.isoformat(), None)
                    suspicious_files.pop(requested_date.isoformat(), None)

        if index + 1 < len(requested_dates):
            time.sleep(REQUEST_PAUSE)

    return downloaded_count, network_available


def pick_calc_path() -> str:
    """Повертає шлях до збірки calc для поточної системи."""
    system_name = platform.system()
    if system_name == "Darwin":
        relative_path = os.path.join("Release", "mac", "calc")
    elif system_name == "Windows":
        relative_path = os.path.join("Release", "win", "calc.exe")
    else:
        raise RuntimeError(f"Непідтримувана операційна система: {system_name}")
    return os.path.join(ROOT_DIR, relative_path)


def _write_log(
    downloaded_count: int,
    total_files: int,
    mode: str,
    exit_code: int,
) -> bool:
    """Дописує один підсумковий рядок до log.txt."""
    log_line = (
        f"{datetime.now().astimezone().isoformat(timespec='seconds')} | "
        f"Завантажено файлів: {downloaded_count} | "
        f"Усього файлів у data/: {total_files} | "
        f"Режим: {mode} | Код завершення: {exit_code}\n"
    )
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as log_file:
            log_file.write(log_line)
    except OSError as error:
        print(f"Не вдалося записати журнал {LOG_PATH}: {error}")
        return False
    return True


def main() -> int:
    """Перевіряє та оновлює дані, запускає GUI і підсумовує роботу."""
    RUN_INFO.clear()
    downloaded_count = 0
    exit_code = 1
    mode = "демо-режим"
    calc_path = ""
    network_available = False
    valid_files: dict[str, str] = {}

    print("[Крок 1/6] Перевірка даних за сьогодні та якості наявних файлів...")
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        valid_files, suspicious_files = _inspect_existing_files()
        today = date.today()
        today_text = today.isoformat()
        today_path = os.path.join(DATA_DIR, f"rates_{today_text}.json")
        today_exists = os.path.isfile(today_path)
        today_valid = today_text in valid_files
        if today_valid:
            print(f"Коректний файл за сьогодні знайдено: {os.path.basename(today_path)}.")
        elif today_exists:
            print(
                f"Файл за сьогодні існує, але є підозрілим: "
                f"{os.path.basename(today_path)}."
            )
        else:
            print("Файл за сьогодні відсутній.")
        recent_count = _recent_history_count(valid_files, today)
        print(
            f"Коректних файлів за останні {HISTORY_DAYS} днів: {recent_count}."
        )

        refresh_needed = (
            not today_valid
            or recent_count < MIN_HISTORY_FILES
            or bool(suspicious_files)
        )

        print("[Крок 2/6] Перевірка історії та завантаження даних за 14 днів...")
        if refresh_needed:
            downloaded_count, network_available = _refresh_history(
                suspicious_files
            )
        else:
            print(
                f"Є {len(valid_files)} коректних файлів і файл за сьогодні; "
                "оновлення не потрібне."
            )

        valid_files, remaining_suspicious = _inspect_existing_files()
        if remaining_suspicious:
            print(
                f"Залишено підозрілих файлів: {len(remaining_suspicious)}."
            )
            RUN_INFO.append(
                f"Залишено підозрілих файлів: {len(remaining_suspicious)}."
            )

        print("[Крок 3/6] Перевірка наявності придатних даних...")
        if refresh_needed and not network_available:
            if valid_files:
                warning = (
                    "Попередження: API НБУ недоступний; підозрілі файли "
                    "не видалено. Продовжую зі старими коректними даними."
                )
                print(warning)
                RUN_INFO.append(warning)
            else:
                warning = (
                    "Попередження: API НБУ недоступний і коректних старих "
                    "файлів немає."
                )
                print(warning)
                RUN_INFO.append(warning)

        if not valid_files:
            message = (
                "Помилка: немає коректних файлів курсів "
                f"(потрібно щонайменше {MIN_RECORDS} записів у файлі)."
            )
            print(message)
            RUN_INFO.append(message)
        else:
            print(f"Знайдено коректних файлів: {len(valid_files)}.")

        print("[Крок 4/6] Визначення calc і завантаження графічного інтерфейсу...")
        try:
            calc_path = pick_calc_path()
            print(f"Шлях до calc: {calc_path}")
            if os.path.isfile(calc_path):
                mode = "calc"
            else:
                mode = "демо-режим"
                warning = (
                    "Попередження: файл calc не знайдено; GUI працюватиме "
                    "в демо-режимі."
                )
                print(warning)
                RUN_INFO.append(warning)
        except RuntimeError as error:
            message = str(error)
            print(f"Помилка: {message}")
            RUN_INFO.append(message)

        gui_module = None
        if valid_files and calc_path:
            try:
                import gui as gui_module
            except ImportError as error:
                if getattr(error, "name", "") in {"tkinter", "_tkinter"}:
                    message = (
                        "Не вдалося імпортувати tkinter. На macOS встановіть "
                        "підтримку командою: brew install python-tk"
                    )
                else:
                    message = f"Не вдалося імпортувати графічний інтерфейс: {error}"
                print(f"Помилка: {message}")
                RUN_INFO.append(message)

        print("[Крок 5/6] Запуск графічного інтерфейсу...")
        if not valid_files:
            print("GUI не запускається: немає коректних файлів даних.")
        elif not calc_path:
            print("GUI не запускається: не вдалося визначити шлях до calc.")
        elif gui_module is None:
            print("GUI не запускається через помилку імпорту.")
        else:
            try:
                exit_code = gui_module.run(DATA_DIR, calc_path)
            except Exception as error:
                message = f"Помилка під час роботи GUI: {error}"
                print(message)
                RUN_INFO.append(message)
                exit_code = 1
    except Exception as error:
        message = f"Помилка під час підготовки програми: {error}"
        print(message)
        RUN_INFO.append(message)
        exit_code = 1

    total_files = len(_rate_files())
    print("[Крок 6/6] Запис підсумку до log.txt...")
    if not _write_log(downloaded_count, total_files, mode, exit_code):
        exit_code = 1

    if exit_code == 0:
        print(
            "Роботу програми завершено успішно. "
            f"Завантажено файлів: {downloaded_count}; "
            f"усього у data/: {total_files}; режим: {mode}."
        )
    else:
        print(
            f"Програму завершено з помилкою (код {exit_code}). "
            f"Файлів у data/: {total_files}; режим: {mode}."
        )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

"""Головний сценарій програми аналізу курсів валют НБУ."""

import json
import os
import ssl
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
LOG_PATH = ROOT_DIR / "log.txt"
SYSTEM_CA_FILE = Path("/etc/ssl/cert.pem")
RUN_INFO: list[str] = []
DOWNLOAD_FAILED = False


def _ssl_context() -> ssl.SSLContext:
    """Створює TLS-контекст із системними сертифікатами macOS за наявності."""
    if sys.platform == "darwin" and SYSTEM_CA_FILE.is_file():
        return ssl.create_default_context(cafile=str(SYSTEM_CA_FILE))
    return ssl.create_default_context()


def _data_files() -> list[Path]:
    """Повертає файли курсів валют у папці даних."""
    return sorted(DATA_DIR.glob("rates_*.json"))


def download(requested_date: date) -> bool:
    """Завантажує курси НБУ за дату та зберігає їх без перезапису файлів."""
    global DOWNLOAD_FAILED

    url = (
        "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange"
        f"?json&date={requested_date:%Y%m%d}"
    )

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with urlopen(url, timeout=10, context=_ssl_context()) as response:
            data = json.loads(response.read().decode("utf-8"))

        if not isinstance(data, list):
            raise ValueError("Відповідь НБУ має бути масивом даних.")
        if not data:
            RUN_INFO.append(f"НБУ не повернув дані за {requested_date}.")
            return False
        if not isinstance(data[0], dict) or "exchangedate" not in data[0]:
            raise ValueError("У відповіді НБУ відсутнє поле exchangedate.")

        exchange_date = datetime.strptime(
            data[0]["exchangedate"], "%d.%m.%Y"
        ).date()
        file_path = DATA_DIR / f"rates_{exchange_date.isoformat()}.json"

        try:
            with file_path.open("x", encoding="utf-8") as data_file:
                json.dump(data, data_file, ensure_ascii=False, indent=2)
        except FileExistsError:
            RUN_INFO.append(f"Файл {file_path.name} вже існує; пропущено.")
            return True

        message = f"Завантажено дані за {exchange_date} у {file_path.name}."
        RUN_INFO.append(message)
        print(message)
        return True
    except (
        OSError,
        TimeoutError,
        URLError,
        json.JSONDecodeError,
        UnicodeDecodeError,
        ValueError,
        TypeError,
        KeyError,
    ) as error:
        DOWNLOAD_FAILED = True
        message = f"Не вдалося завантажити дані за {requested_date}: {error}"
        RUN_INFO.append(message)
        return False


def check_today() -> bool:
    """Перевіряє наявність файлу за сьогодні та завантажує його за потреби."""
    today = date.today()
    today_file = DATA_DIR / f"rates_{today.isoformat()}.json"
    if today_file.exists():
        RUN_INFO.append(f"Файл курсів за сьогодні вже є: {today_file.name}.")
        return True
    return download(today)


def fill_history(days: int = 10) -> int:
    """Завантажує дані за останні дні, включно із сьогоднішнім."""
    successful_downloads = 0
    for offset in range(days):
        requested_date = date.today() - timedelta(days=offset)
        if download(requested_date):
            successful_downloads += 1
    return successful_downloads


def pick_calc_path() -> str:
    """Вибирає шлях до обчислювального модуля для поточної ОС."""
    if sys.platform == "darwin":
        calc_path = ROOT_DIR / "Release" / "mac" / "calc"
    elif os.name == "nt":
        calc_path = ROOT_DIR / "Release" / "win" / "calc.exe"
    else:
        raise RuntimeError(f"Непідтримувана операційна система: {sys.platform}")
    return str(calc_path)


def write_log(exit_code: int) -> bool:
    """Записує підсумок запуску до log.txt."""
    log_lines = [
        f"Дата і час: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "Інформація про завантаження:",
        *(RUN_INFO or ["Завантаження не виконувалося."]),
        f"Кількість файлів даних: {len(_data_files())}",
        f"Код завершення: {exit_code}",
    ]

    try:
        with LOG_PATH.open("a", encoding="utf-8") as log_file:
            log_file.write("\n".join(log_lines) + "\n\n")
        return True
    except OSError as error:
        print(f"Не вдалося записати протокол {LOG_PATH}: {error}")
        return False


def main() -> int:
    """Завантажує дані, запускає GUI та записує результат роботи."""
    global DOWNLOAD_FAILED

    RUN_INFO.clear()
    DOWNLOAD_FAILED = False
    exit_code = 1

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if _data_files():
            check_today()
        else:
            RUN_INFO.append("Папка даних порожня; завантаження історії за 10 днів.")
            fill_history()

        data_files = _data_files()
        if DOWNLOAD_FAILED and data_files:
            print(
                "Попередження: не вдалося отримати частину даних з інтернету. "
                "Продовжую роботу з наявними файлами."
            )

        if not data_files:
            message = "Помилка: немає файлів курсів валют для роботи."
            RUN_INFO.append(message)
            print(message)
        else:
            import gui

            exit_code = gui.run(str(DATA_DIR), pick_calc_path())
    except Exception as error:
        message = f"Помилка під час роботи програми: {error}"
        RUN_INFO.append(message)
        print(message)

    if not write_log(exit_code):
        exit_code = 1

    if exit_code == 0:
        print("Роботу програми завершено успішно.")
    else:
        print(f"Програму завершено з помилкою (код {exit_code}).")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

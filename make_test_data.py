"""Створює локальний набір тестових курсів у форматі НБУ."""

import json
import os
import random
from datetime import date, timedelta


CURRENCIES = (
    (840, "Долар США", "USD", 41.5),
    (978, "Євро", "EUR", 44.2),
    (826, "Фунт стерлінгів", "GBP", 52.8),
    (985, "Злотий", "PLN", 10.3),
    (756, "Швейцарський франк", "CHF", 47.1),
    (124, "Канадський долар", "CAD", 29.4),
    (392, "Єна", "JPY", 0.28),
    (156, "Юань Женьміньбі", "CNY", 5.8),
    (203, "Чеська крона", "CZK", 1.75),
    (36, "Австралійський долар", "AUD", 27.1),
)


def main() -> None:
    """Записує десять дат з десятьма валютами у папку data/."""
    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(data_dir, exist_ok=True)
    random.seed()

    current_rates = {code: base_rate for _r030, _name, code, base_rate in CURRENCIES}
    for offset in reversed(range(10)):
        current_date = date.today() - timedelta(days=offset)
        records = []
        for r030, name, code, _base_rate in CURRENCIES:
            if offset < 9:
                current_rates[code] *= 1 + random.uniform(-0.004, 0.004)
            records.append(
                {
                    "r030": r030,
                    "txt": name,
                    "rate": round(current_rates[code], 5),
                    "cc": code,
                    "exchangedate": current_date.strftime("%d.%m.%Y"),
                }
            )

        filename = f"rates_{current_date.isoformat()}.json"
        file_path = os.path.join(data_dir, filename)
        with open(file_path, "w", encoding="utf-8") as data_file:
            json.dump(records, data_file, ensure_ascii=False, indent=2)
            data_file.write("\n")

    print(f"Створено 10 файлів тестових даних у: {data_dir}")


if __name__ == "__main__":
    main()

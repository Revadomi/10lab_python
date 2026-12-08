"""Створює тестові курси НБУ у data_test/, не змінюючи робочу папку data/."""

import json
import os
import random
from datetime import date, timedelta


PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(PROJECT_DIR, "data_test")
PROTECTED_DATA_DIR = os.path.join(PROJECT_DIR, "data")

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
    (946, "Румунський лей", "RON", 8.9),
    (752, "Шведська крона", "SEK", 3.9),
    (578, "Норвезька крона", "NOK", 3.8),
    (208, "Данська крона", "DKK", 5.9),
    (348, "Угорський форинт", "HUF", 0.11),
    (949, "Турецька ліра", "TRY", 1.2),
    (702, "Сінгапурський долар", "SGD", 31.0),
    (554, "Новозеландський долар", "NZD", 24.7),
    (344, "Гонконгський долар", "HKD", 5.3),
    (410, "Південнокорейська вона", "KRW", 0.03),
    (356, "Індійська рупія", "INR", 0.5),
    (360, "Індонезійська рупія", "IDR", 0.0026),
    (458, "Малайзійський рингіт", "MYR", 9.4),
    (764, "Таїландський бат", "THB", 1.2),
    (376, "Новий ізраїльський шекель", "ILS", 11.4),
    (784, "Дирхам ОАЕ", "AED", 11.3),
    (682, "Саудівський ріал", "SAR", 11.1),
    (414, "Кувейтський динар", "KWD", 135.0),
    (48, "Бахрейнський динар", "BHD", 110.0),
    (634, "Катарський ріал", "QAR", 11.4),
    (710, "Південноафриканський ранд", "ZAR", 2.3),
    (484, "Мексиканське песо", "MXN", 2.4),
    (986, "Бразильський реал", "BRL", 7.2),
    (818, "Єгипетський фунт", "EGP", 0.85),
    (981, "Грузинський ларі", "GEL", 15.2),
    (498, "Молдовський лей", "MDL", 2.3),
    (352, "Ісландська крона", "ISK", 0.3),
    (941, "Сербський динар", "RSD", 0.38),
    (608, "Філіппінське песо", "PHP", 0.73),
    (704, "В'єтнамський донг", "VND", 0.0017),
)


def _validate_output_dir(output_dir: str) -> None:
    """Забороняє вивід у робочу папку data/."""
    normalized_output = os.path.normcase(os.path.abspath(output_dir))
    normalized_data = os.path.normcase(os.path.abspath(PROTECTED_DATA_DIR))
    if normalized_output == normalized_data or os.path.normpath(output_dir) == "data":
        raise ValueError("Заборонено записувати тестові файли у папку data/.")


def main() -> None:
    """Створює 10 файлів за останні 10 календарних днів у data_test/."""
    output_dir = OUTPUT_DIR
    try:
        _validate_output_dir(output_dir)
    except ValueError as error:
        raise SystemExit(str(error)) from error

    os.makedirs(output_dir, exist_ok=True)
    rates = {code: base_rate for _r030, _name, code, base_rate in CURRENCIES}

    for offset in reversed(range(10)):
        current_date = date.today() - timedelta(days=offset)
        records = []
        for r030, name, code, _base_rate in CURRENCIES:
            if offset < 9:
                rates[code] *= 1 + random.uniform(-0.004, 0.004)
            records.append(
                {
                    "r030": r030,
                    "txt": name,
                    "rate": round(rates[code], 5),
                    "cc": code,
                    "exchangedate": current_date.strftime("%d.%m.%Y"),
                    "special": None,
                }
            )

        filename = f"rates_{current_date.isoformat()}.json"
        file_path = os.path.join(output_dir, filename)
        with open(file_path, "w", encoding="utf-8") as data_file:
            json.dump(records, data_file, ensure_ascii=False, indent=2)
            data_file.write("\n")

    print(f"Створено 10 файлів із 40 валютами у: {output_dir}")


if __name__ == "__main__":
    main()

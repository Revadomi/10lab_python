
import glob
import json
import os
import subprocess
import tkinter as tk
from tkinter import messagebox, ttk


class CurrencyApp:
    """Вікно для перегляду курсів і запуску обчислювальних задач."""

    def __init__(self, root: tk.Tk, data_dir: str, calc_path: str) -> None:
        self.root = root
        self.data_dir = data_dir
        self.calc_path = calc_path
        self.demo_mode = not os.path.exists(calc_path)
        self.rate_files: list[tuple[str, str]] = []
        self.current_data: list[dict] = []
        self.current_file = ""
        self.edit_entry: ttk.Entry | None = None

        self.root.title("Курси валют НБУ")
        self.root.geometry("1100x780")
        self.root.minsize(820, 600)

        self.date_var = tk.StringVar()
        self.currency_var = tk.StringVar()
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar()

        self._create_menu()
        self._create_widgets()
        self.search_var.trace_add("write", self._filter_table)
        self.refresh_files()

    def _create_menu(self) -> None:
        """Створює меню програми."""
        menu_bar = tk.Menu(self.root)

        file_menu = tk.Menu(menu_bar, tearoff=False)
        file_menu.add_command(label="Оновити список", command=self.refresh_files)
        file_menu.add_separator()
        file_menu.add_command(label="Вийти", command=self.root.destroy)
        menu_bar.add_cascade(label="Файл", menu=file_menu)

        tasks_menu = tk.Menu(menu_bar, tearoff=False)
        tasks_menu.add_command(label="Задача 1", command=self.show_task_one)
        tasks_menu.add_command(
            label="Задача 2", command=lambda: self.run_calculation("stats")
        )
        tasks_menu.add_command(
            label="Задача 3", command=lambda: self.run_calculation("change")
        )
        tasks_menu.add_command(
            label="Задача 4", command=lambda: self.run_calculation("top")
        )
        menu_bar.add_cascade(label="Задачі", menu=tasks_menu)

        help_menu = tk.Menu(menu_bar, tearoff=False)
        help_menu.add_command(label="Про програму", command=self.show_about)
        menu_bar.add_cascade(label="Довідка", menu=help_menu)

        self.root.config(menu=menu_bar)

    def _create_widgets(self) -> None:
        """Розміщує загальні елементи, таблицю, графік і результати."""
        controls = ttk.Frame(self.root, padding=(10, 8))
        controls.pack(fill="x")

        ttk.Label(controls, text="Дата:").pack(side="left")
        self.date_combo = ttk.Combobox(
            controls, textvariable=self.date_var, state="readonly", width=14
        )
        self.date_combo.pack(side="left", padx=(5, 16))
        self.date_combo.bind("<<ComboboxSelected>>", self._load_selected_date)

        ttk.Label(controls, text="Валюта (CC):").pack(side="left")
        self.currency_combo = ttk.Combobox(
            controls, textvariable=self.currency_var, state="readonly", width=10
        )
        self.currency_combo.pack(side="left", padx=(5, 16))
        self.currency_combo.bind("<<ComboboxSelected>>", self._draw_chart)

        ttk.Label(controls, text="Пошук:").pack(side="left")
        self.search_entry = ttk.Entry(controls, textvariable=self.search_var, width=24)
        self.search_entry.pack(side="left", padx=5)

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        self.task_frame = ttk.Frame(self.notebook, padding=8)
        self.results_frame = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.task_frame, text="Задача 1")
        self.notebook.add(self.results_frame, text="Результати")

        table_frame = ttk.Frame(self.task_frame)
        table_frame.pack(fill="both", expand=True)
        columns = ("cc", "txt", "rate")
        self.tree = ttk.Treeview(
            table_frame, columns=columns, show="headings", selectmode="browse"
        )
        self.tree.heading("cc", text="Код")
        self.tree.heading("txt", text="Назва")
        self.tree.heading("rate", text="Курс")
        self.tree.column("cc", width=100, anchor="center")
        self.tree.column("txt", width=480, anchor="w")
        self.tree.column("rate", width=140, anchor="e")
        self.tree.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.tree.yview
        )
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", self._begin_rate_edit)

        save_row = ttk.Frame(self.task_frame)
        save_row.pack(fill="x", pady=(6, 8))
        ttk.Button(save_row, text="Зберегти", command=self.save_rate).pack(side="right")

        ttk.Label(self.task_frame, text="Динаміка курсу за всіма датами:").pack(
            anchor="w", pady=(0, 4)
        )
        self.chart = tk.Canvas(
            self.task_frame, height=270, background="white", highlightthickness=1
        )
        self.chart.pack(fill="x", expand=False)
        self.chart.bind("<Configure>", self._draw_chart)

        ttk.Label(self.results_frame, text="Результат обчислення:").pack(anchor="w")
        self.result_text = tk.Text(self.results_frame, wrap="word", height=20)
        self.result_text.pack(fill="both", expand=True, pady=(5, 0))
        self.result_text.configure(state="disabled")

        status_bar = ttk.Label(
            self.root, textvariable=self.status_var, relief="sunken", anchor="w"
        )
        status_bar.pack(side="bottom", fill="x")

    def _file_list(self) -> list[tuple[str, str]]:
        """Повертає файли курсів у порядку від найновішого до найстарішого."""
        pattern = os.path.join(self.data_dir, "rates_*.json")
        files = []
        for path in glob.glob(pattern):
            name = os.path.basename(path)
            date = name[len("rates_") : -len(".json")]
            if (
                len(date) == 10
                and date[4] == "-"
                and date[7] == "-"
                and date.replace("-", "").isdigit()
            ):
                files.append((date, path))
        return sorted(files, key=lambda item: item[0], reverse=True)

    def _read_rates(self, path: str) -> list[dict]:
        """Читає масив курсів із JSON-файлу."""
        with open(path, "r", encoding="utf-8") as data_file:
            data = json.load(data_file)
        if not isinstance(data, list):
            raise ValueError("Файл курсів має містити JSON-масив.")
        return data

    def refresh_files(self) -> None:
        """Оновлює список дат, валют, таблицю та рядок стану."""
        self._cancel_rate_edit()
        previous_date = self.date_var.get()
        self.rate_files = self._file_list()
        dates = [date for date, _ in self.rate_files]
        self.date_combo.configure(values=dates)

        if dates:
            selected_date = previous_date if previous_date in dates else dates[0]
            self.date_var.set(selected_date)
            self._load_selected_date()
            self._load_currency_codes()
        else:
            self.date_var.set("")
            self.currency_var.set("")
            self.currency_combo.configure(values=[])
            self.current_data = []
            self.current_file = ""
            self._fill_table()
            self._draw_chart()

        latest_date = dates[0] if dates else "немає"
        mode = "демо-режим" if self.demo_mode else "calc"
        self.status_var.set(
            f"Файлів: {len(self.rate_files)} | Остання дата: {latest_date} | Режим: {mode}"
        )

    def _load_selected_date(self, _event: tk.Event | None = None) -> None:
        """Завантажує курси обраної дати та оновлює таблицю."""
        self._cancel_rate_edit()
        selected_date = self.date_var.get()
        self.current_file = ""
        for date, path in self.rate_files:
            if date == selected_date:
                self.current_file = path
                break

        if not self.current_file:
            self.current_data = []
            self._fill_table()
            return

        try:
            self.current_data = self._read_rates(self.current_file)
        except (OSError, ValueError) as error:
            self.current_data = []
            self._fill_table()
            messagebox.showerror("Помилка читання", str(error), parent=self.root)
            return
        self._fill_table()

    def _load_currency_codes(self) -> None:
        """Заповнює список валют кодами з найновішого файлу."""
        if not self.rate_files:
            return
        latest_path = self.rate_files[0][1]
        try:
            latest_data = self._read_rates(latest_path)
        except (OSError, ValueError) as error:
            messagebox.showerror("Помилка читання", str(error), parent=self.root)
            return

        codes = sorted(
            {
                str(item.get("cc", "")).upper()
                for item in latest_data
                if isinstance(item, dict) and item.get("cc")
            }
        )
        old_code = self.currency_var.get()
        self.currency_combo.configure(values=codes)
        if old_code in codes:
            self.currency_var.set(old_code)
        elif codes:
            self.currency_var.set(codes[0])
        else:
            self.currency_var.set("")
        self._draw_chart()

    def _fill_table(self) -> None:
        """Показує у таблиці записи, що відповідають пошуковому рядку."""
        for item_id in self.tree.get_children():
            self.tree.delete(item_id)

        query = self.search_var.get().casefold().strip()
        for index, item in enumerate(self.current_data):
            if not isinstance(item, dict):
                continue
            code = str(item.get("cc", ""))
            name = str(item.get("txt", ""))
            rate = item.get("rate", "")
            if query and query not in code.casefold() and query not in name.casefold():
                continue
            try:
                shown_rate = f"{float(rate):.4f}"
            except (TypeError, ValueError):
                shown_rate = str(rate)
            self.tree.insert(
                "", "end", iid=str(index), values=(code, name, shown_rate)
            )

    def _filter_table(self, *_args: str) -> None:
        """Фільтрує таблицю під час введення тексту."""
        self._fill_table()

    def _begin_rate_edit(self, event: tk.Event) -> None:
        """Відкриває поле редагування при подвійному кліку по курсу."""
        row_id = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)
        if not row_id or column != "#3":
            return

        bounds = self.tree.bbox(row_id, "rate")
        if not bounds:
            return
        self.tree.selection_set(row_id)
        self.tree.focus(row_id)
        self._cancel_rate_edit()
        x, y, width, height = bounds
        self.edit_entry = ttk.Entry(self.tree)
        self.edit_entry.place(x=x, y=y, width=width, height=height)
        self.edit_entry.insert(0, self.tree.set(row_id, "rate"))
        self.edit_entry.selection_range(0, "end")
        self.edit_entry.focus_set()
        self.edit_entry.bind("<Return>", lambda _event: self.save_rate())

    def _cancel_rate_edit(self) -> None:
        """Закриває поле редагування, якщо воно відкрите."""
        if self.edit_entry is not None:
            self.edit_entry.destroy()
            self.edit_entry = None

    def save_rate(self) -> None:
        """Перевіряє та записує змінений курс у файл обраної дати."""
        if self.edit_entry is None:
            selection = self.tree.selection()
            if not selection:
                messagebox.showinfo(
                    "Збереження", "Спочатку двічі натисніть на курс у таблиці.",
                    parent=self.root,
                )
                return
            row_id = selection[0]
            bounds = self.tree.bbox(row_id, "rate")
            if not bounds:
                return
            x, y, width, height = bounds
            self.edit_entry = ttk.Entry(self.tree)
            self.edit_entry.place(x=x, y=y, width=width, height=height)
            self.edit_entry.insert(0, self.tree.set(row_id, "rate"))
            self.edit_entry.focus_set()
            return

        selection = self.tree.selection()
        if not selection or not self.current_file:
            messagebox.showerror(
                "Помилка збереження", "Не вибрано запис або файл дати.",
                parent=self.root,
            )
            return

        try:
            new_rate = float(self.edit_entry.get().replace(",", "."))
        except ValueError:
            messagebox.showerror("Некоректний курс", "Введіть числове значення.", parent=self.root)
            return
        if new_rate != new_rate or new_rate in (float("inf"), float("-inf")):
            messagebox.showerror("Некоректний курс", "Введіть скінченне число.", parent=self.root)
            return

        try:
            record_index = int(selection[0])
            self.current_data[record_index]["rate"] = new_rate
            with open(self.current_file, "w", encoding="utf-8") as data_file:
                json.dump(
                    self.current_data,
                    data_file,
                    ensure_ascii=False,
                    indent=2,
                )
        except (OSError, IndexError, KeyError, TypeError, ValueError) as error:
            messagebox.showerror("Помилка збереження", str(error), parent=self.root)
            return

        self._cancel_rate_edit()
        self._fill_table()
        self._draw_chart()
        messagebox.showinfo("Збережено", "Зміни курсу записано у файл.", parent=self.root)

    def _all_rate_data(self) -> list[tuple[str, list[dict]]]:
        """Читає дані всіх файлів від найстарішої дати до найновішої."""
        results = []
        for date, path in reversed(self.rate_files):
            results.append((date, self._read_rates(path)))
        return results

    def _draw_chart(self, _event: tk.Event | None = None) -> None:
        """Малює графік курсу обраної валюти на Canvas."""
        if not hasattr(self, "chart"):
            return
        self.chart.delete("all")
        width = max(self.chart.winfo_width(), 420)
        height = max(self.chart.winfo_height(), 200)
        left, right, top, bottom = 62, width - 18, 24, height - 58
        code = self.currency_var.get().upper()

        points = []
        try:
            for date, rates in self._all_rate_data():
                for item in rates:
                    if isinstance(item, dict) and str(item.get("cc", "")).upper() == code:
                        points.append((date, float(item["rate"])))
                        break
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.chart.create_text(
                width // 2, height // 2, text=f"Не вдалося побудувати графік: {error}"
            )
            return

        if not points:
            self.chart.create_text(
                width // 2,
                height // 2,
                text="Немає даних для побудови графіка.",
            )
            return

        values = [rate for _, rate in points]
        minimum = min(values)
        maximum = max(values)
        value_range = maximum - minimum
        padding = max(abs(maximum) * 0.05, 0.1) if value_range == 0 else value_range * 0.12
        low = minimum - padding
        high = maximum + padding
        chart_width = max(right - left, 1)
        chart_height = max(bottom - top, 1)

        self.chart.create_line(left, top, left, bottom, fill="#555555")
        self.chart.create_line(left, bottom, right, bottom, fill="#555555")
        self.chart.create_text(
            left - 7, top, text=f"{maximum:.4f}", anchor="e", fill="#333333"
        )
        self.chart.create_text(
            left - 7, bottom, text=f"{minimum:.4f}", anchor="e", fill="#333333"
        )

        coordinates = []
        count = len(points)
        for index, (date, rate) in enumerate(points):
            x = left + (chart_width * index / max(count - 1, 1))
            y = bottom - ((rate - low) / (high - low)) * chart_height
            coordinates.extend((x, y))
            label = date if count <= 7 else date[5:]
            label_y = bottom + (15 if index % 2 == 0 else 30)
            self.chart.create_text(
                x, label_y, text=label, anchor="n", fill="#333333", font=("TkDefaultFont", 8)
            )

        if len(points) > 1:
            self.chart.create_line(*coordinates, fill="#1769aa", width=2)
        for index in range(0, len(coordinates), 2):
            x, y = coordinates[index], coordinates[index + 1]
            self.chart.create_oval(
                x - 3, y - 3, x + 3, y + 3, fill="#1769aa", outline="#1769aa"
            )

    def show_task_one(self) -> None:
        """Переходить до таблиці та графіка першої задачі."""
        self.notebook.select(self.task_frame)

    def run_calculation(self, operation: str) -> None:
        """Запускає calc або демо-обчислення та показує результат."""
        code = self.currency_var.get().upper()
        if operation != "top" and not code:
            messagebox.showerror(
                "Немає валюти", "У найновішому файлі немає кодів валют.",
                parent=self.root,
            )
            return

        try:
            if self.demo_mode:
                result = self._demo_calculation(operation, code)
            else:
                result = self._run_calc(operation, code)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            messagebox.showerror("Помилка обчислення", str(error), parent=self.root)
            return

        if "error" in result:
            messagebox.showerror(
                "Помилка обчислення", str(result["error"]), parent=self.root
            )
            return

        self._show_result(operation, result)
        self.notebook.select(self.results_frame)

    def _run_calc(self, operation: str, code: str) -> dict:
        """Викликає зовнішню програму та перевіряє її відповідь."""
        command = [self.calc_path, self.data_dir, operation]
        if operation != "top":
            command.append(code)
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
            )
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Час очікування відповіді calc вичерпано.") from error
        except OSError as error:
            raise RuntimeError(f"Не вдалося запустити calc: {error}") from error

        if completed.returncode != 0:
            details = completed.stderr.strip() or completed.stdout.strip()
            raise RuntimeError(details or f"calc завершився з кодом {completed.returncode}.")

        try:
            result = json.loads(completed.stdout.strip())
        except ValueError as error:
            raise ValueError("calc повернув некоректний JSON.") from error
        if not isinstance(result, dict):
            raise ValueError("calc має повернути JSON-об'єкт.")
        return result

    def _demo_calculation(self, operation: str, code: str) -> dict:
        """Виконує обчислення за файлами даних, якщо calc відсутній."""
        dated_rates = self._all_rate_data()
        if not dated_rates:
            return {"error": "У папці data немає файлів курсів."}

        if operation == "stats":
            observations = []
            for date, rates in dated_rates:
                for item in rates:
                    if isinstance(item, dict) and str(item.get("cc", "")).upper() == code:
                        observations.append((date, float(item["rate"])))
                        break
            if not observations:
                return {"error": f"Для валюти {code} немає даних."}
            values = [rate for _, rate in observations]
            min_date, min_rate = min(observations, key=lambda item: item[1])
            max_date, max_rate = max(observations, key=lambda item: item[1])
            return {
                "cc": code,
                "days": len(observations),
                "avg": round(sum(values) / len(values), 4),
                "min": round(min_rate, 4),
                "max": round(max_rate, 4),
                "min_date": min_date,
                "max_date": max_date,
            }

        if operation == "change":
            observations = []
            for date, rates in dated_rates:
                for item in rates:
                    if isinstance(item, dict) and str(item.get("cc", "")).upper() == code:
                        observations.append((date, float(item["rate"])))
                        break
            if len(observations) < 2:
                return {"error": f"Для {code} потрібні дані щонайменше за дві дати."}
            from_date, from_rate = observations[0]
            to_date, to_rate = observations[-1]
            if from_rate == 0:
                return {"error": "Неможливо обчислити відсоткову зміну від нульового курсу."}
            return {
                "cc": code,
                "from_date": from_date,
                "to_date": to_date,
                "from_rate": round(from_rate, 4),
                "to_rate": round(to_rate, 4),
                "change_pct": round((to_rate - from_rate) / from_rate * 100, 2),
            }

        if operation == "top":
            if len(dated_rates) < 2:
                return {"error": "Для порівняння потрібні дані щонайменше за дві дати."}
            from_date, from_rates = dated_rates[0]
            to_date, to_rates = dated_rates[-1]
            first = {
                str(item.get("cc", "")).upper(): float(item["rate"])
                for item in from_rates
                if isinstance(item, dict) and item.get("cc") and "rate" in item
            }
            last = {
                str(item.get("cc", "")).upper(): float(item["rate"])
                for item in to_rates
                if isinstance(item, dict) and item.get("cc") and "rate" in item
            }
            changes = []
            for currency in first.keys() & last.keys():
                if first[currency] != 0:
                    change = (last[currency] - first[currency]) / first[currency] * 100
                    changes.append({"cc": currency, "change_pct": round(change, 2)})
            growth = sorted(
                (item for item in changes if item["change_pct"] > 0),
                key=lambda item: (-item["change_pct"], item["cc"]),
            )[:5]
            fall = sorted(
                (item for item in changes if item["change_pct"] < 0),
                key=lambda item: (item["change_pct"], item["cc"]),
            )[:5]
            return {
                "from_date": from_date,
                "to_date": to_date,
                "growth": growth,
                "fall": fall,
            }

        return {"error": "Невідома задача."}

    def _show_result(self, operation: str, result: dict) -> None:
        """Форматує відповідь calc для читання у текстовому полі."""
        lines = []
        if operation == "stats":
            lines = [
                f"Валюта: {result.get('cc', '')}",
                f"Кількість днів: {result.get('days', '')}",
                f"Середній курс: {self._number(result.get('avg'))}",
                f"Мінімальний курс: {self._number(result.get('min'))} ({result.get('min_date', '')})",
                f"Максимальний курс: {self._number(result.get('max'))} ({result.get('max_date', '')})",
            ]
        elif operation == "change":
            lines = [
                f"Валюта: {result.get('cc', '')}",
                f"Період: {result.get('from_date', '')} — {result.get('to_date', '')}",
                f"Початковий курс: {self._number(result.get('from_rate'))}",
                f"Кінцевий курс: {self._number(result.get('to_rate'))}",
                f"Зміна: {self._number(result.get('change_pct'), 2)}%",
            ]
        else:
            lines = [
                f"Період: {result.get('from_date', '')} — {result.get('to_date', '')}",
                "",
                "Найбільше зростання:",
                *self._format_currency_changes(result.get("growth", [])),
                "",
                "Найбільше падіння:",
                *self._format_currency_changes(result.get("fall", [])),
            ]

        self.result_text.configure(state="normal")
        self.result_text.delete("1.0", "end")
        self.result_text.insert("1.0", "\n".join(lines))
        self.result_text.configure(state="disabled")

    def _format_currency_changes(self, changes: list) -> list[str]:
        """Форматує список валютних змін."""
        lines = []
        for item in changes:
            if isinstance(item, dict):
                lines.append(
                    f"  {item.get('cc', '')}: {self._number(item.get('change_pct'), 2)}%"
                )
        return lines or ["  Немає даних."]

    @staticmethod
    def _number(value: object, digits: int = 4) -> str:
        """Повертає число у форматі з фіксованою кількістю знаків."""
        try:
            return f"{float(value):.{digits}f}"
        except (TypeError, ValueError):
            return str(value)

    def show_about(self) -> None:
        """Показує коротку інформацію про програму."""
        messagebox.showinfo(
            "Про програму",
            "Перегляд курсів валют НБУ та обчислення статистики.\n"
            "Авторський навчальний проєкт.",
            parent=self.root,
        )


def run(data_dir: str, calc_path: str) -> int:
    """Створює вікно та працює до його закриття."""
    root = tk.Tk()
    CurrencyApp(root, data_dir, calc_path)
    root.mainloop()
    return 0

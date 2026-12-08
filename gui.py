"""Графічний інтерфейс для перегляду й аналізу курсів валют НБУ."""

import json
import math
import os
import re
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk


RATE_FILE_RE = re.compile(r"rates_(\d{4}-\d{2}-\d{2})\.json\Z")


class App:
    """Головне вікно програми."""

    def __init__(self, root: tk.Tk, data_dir: str, calc_path: str) -> None:
        self.root = root
        self.data_dir = data_dir
        self.calc_path = calc_path
        self.demo_mode = not os.path.exists(calc_path)
        self.rate_files: list[tuple[str, str]] = []
        self.data_by_path: dict[str, list[dict[str, object]]] = {}
        self.original_rates: dict[str, list[object]] = {}
        self.dirty_rows: dict[str, set[int]] = {}
        self.current_data: list[dict[str, object]] = []
        self.current_file = ""
        self.edit_entry: ttk.Entry | None = None
        self.edit_row_id = ""
        self.selected_code = ""
        self.sort_column = "cc"
        self.sort_reverse = False
        self._calculating = False

        self.root.title("Курси валют НБУ")
        self.root.geometry("1100x780")
        self.root.minsize(820, 600)
        self.root.protocol("WM_DELETE_WINDOW", self._close_window)

        self.date_var = tk.StringVar()
        self.currency_var = tk.StringVar()
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar()

        self._create_menu()
        self._create_widgets()
        self.search_var.trace_add("write", self._filter_table)
        self.refresh_files()

    # Створює меню програми та системні гарячі клавіші.
    def _create_menu(self) -> None:
        menu_bar = tk.Menu(self.root)

        file_menu = tk.Menu(menu_bar, tearoff=False)
        file_menu.add_command(label="Оновити список", command=self.refresh_files)
        file_menu.add_command(
            label=f"Режим роботи: {'демо-режим' if self.demo_mode else 'calc'}",
            state="disabled",
        )
        self.file_menu = file_menu
        self.mode_menu_index = file_menu.index("end")
        file_menu.add_separator()
        file_menu.add_command(label="Вийти", command=self._close_window)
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

        for key in ("q", "r"):
            command = self._close_window if key == "q" else self.refresh_files
            self.root.bind_all(f"<Command-{key}>", lambda _event, fn=command: fn())
            self.root.bind_all(f"<Control-{key}>", lambda _event, fn=command: fn())

    # Розміщує таблицю, графік, дії та вкладку результатів.
    def _create_widgets(self) -> None:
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
        self.currency_combo.bind("<<ComboboxSelected>>", self._currency_changed)

        ttk.Label(controls, text="Пошук:").pack(side="left")
        ttk.Entry(controls, textvariable=self.search_var, width=24).pack(
            side="left", padx=5
        )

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
        for column, title in (
            ("cc", "Код"),
            ("txt", "Назва"),
            ("rate", "Курс"),
        ):
            self.tree.heading(
                column,
                text=title,
                command=lambda selected=column: self._sort_table(selected),
            )
        self.tree.column("cc", width=100, anchor="center")
        self.tree.column("txt", width=480, anchor="w")
        self.tree.column("rate", width=140, anchor="e")
        self.tree.tag_configure("changed", background="#fff0c2")
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.tree.yview
        )
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", self._begin_rate_edit)
        self.tree.bind("<<TreeviewSelect>>", self._table_selection_changed)

        save_row = ttk.Frame(self.task_frame)
        save_row.pack(fill="x", pady=(6, 8))
        self.save_button = ttk.Button(
            save_row, text="Зберегти", command=self.save_rate, state="disabled"
        )
        self.save_button.pack(side="right")

        ttk.Label(self.task_frame, text="Динаміка курсу за всіма датами:").pack(
            anchor="w", pady=(0, 4)
        )
        self.chart = tk.Canvas(
            self.task_frame,
            height=270,
            background="white",
            highlightthickness=1,
            highlightbackground="#999999",
        )
        self.chart.pack(fill="x", expand=False)
        self.chart.bind("<Configure>", self._draw_chart)

        self.result_buttons: list[ttk.Button] = []
        button_row = ttk.Frame(self.results_frame)
        button_row.pack(fill="x", pady=(0, 8))
        for label, operation in (
            ("Задача 2: статистика", "stats"),
            ("Задача 3: зміна у %", "change"),
            ("Задача 4: топ-5", "top"),
        ):
            button = ttk.Button(
                button_row,
                text=label,
                command=lambda selected=operation: self.run_calculation(selected),
            )
            button.pack(side="left", padx=(0, 8))
            self.result_buttons.append(button)

        self.result_text = tk.Text(self.results_frame, wrap="word", height=12)
        self.result_text.pack(fill="both", expand=True, pady=(4, 0))
        self.result_text.configure(state="disabled")
        self.top_frame = ttk.Frame(self.results_frame)
        self.top_trees: dict[str, ttk.Treeview] = {}
        for title, key in (("Зростання", "growth"), ("Падіння", "fall")):
            section = ttk.LabelFrame(self.top_frame, text=title, padding=6)
            section.pack(side="left", fill="both", expand=True, padx=(0, 8))
            tree = ttk.Treeview(
                section,
                columns=("cc", "change"),
                show="headings",
                height=12,
            )
            tree.heading("cc", text="Код")
            tree.heading("change", text="Зміна %")
            tree.column("cc", width=100, anchor="center")
            tree.column("change", width=130, anchor="e")
            tree.pack(fill="both", expand=True)
            self.top_trees[key] = tree

        ttk.Label(
            self.root, textvariable=self.status_var, relief="sunken", anchor="w"
        ).pack(side="bottom", fill="x")

    # Зчитує лише файли з коректним і точним шаблоном імені.
    def _candidate_files(self) -> list[tuple[str, str]]:
        try:
            names = os.listdir(self.data_dir)
        except FileNotFoundError:
            return []
        except OSError as error:
            messagebox.showerror(
                "Помилка читання", f"Не вдалося прочитати папку даних: {error}",
                parent=self.root,
            )
            return []

        candidates: list[tuple[str, str]] = []
        for name in names:
            match = RATE_FILE_RE.fullmatch(name)
            if not match:
                continue
            date_text = match.group(1)
            try:
                datetime.strptime(date_text, "%Y-%m-%d")
            except ValueError:
                continue
            path = os.path.join(self.data_dir, name)
            if os.path.isfile(path):
                candidates.append((date_text, path))
        return sorted(candidates, key=lambda item: item[0], reverse=True)

    # Перевіряє структуру JSON-масиву курсів.
    @staticmethod
    def _read_rates(path: str) -> list[dict[str, object]]:
        with open(path, "r", encoding="utf-8") as data_file:
            data = json.load(data_file)
        if not isinstance(data, list) or any(
            not isinstance(item, dict) for item in data
        ):
            raise ValueError("Файл має містити JSON-масив об'єктів курсів НБУ.")
        return data

    # Перечитує файли, зберігаючи пошук, валюту та незбережені правки.
    def refresh_files(self) -> None:
        self._cancel_rate_edit()
        self.demo_mode = not os.path.exists(self.calc_path)
        previous_date = self.date_var.get()
        previous_code = self.currency_var.get().upper() or self.selected_code
        errors: list[str] = []
        loaded_files: list[tuple[str, str]] = []

        for date_text, path in self._candidate_files():
            if path not in self.dirty_rows:
                try:
                    records = self._read_rates(path)
                    self.data_by_path[path] = records
                    self.original_rates[path] = [
                        item.get("rate") for item in records
                    ]
                except (OSError, UnicodeError, ValueError) as error:
                    errors.append(f"{os.path.basename(path)}: {error}")
                    self.data_by_path.pop(path, None)
                    self.original_rates.pop(path, None)
                    continue
            loaded_files.append((date_text, path))

        self.rate_files = loaded_files
        dates = [date_text for date_text, _path in loaded_files]
        self.date_combo.configure(values=dates)
        self._load_currency_codes(previous_code)

        if dates:
            self.date_var.set(previous_date if previous_date in dates else dates[0])
            self._load_selected_date()
        else:
            self.date_var.set("")
            self.current_file = ""
            self.current_data = []
            self._fill_table()
            self._draw_chart()

        latest_date = dates[0] if dates else "немає"
        mode = "демо-режим" if self.demo_mode else "calc"
        self.file_menu.entryconfigure(
            self.mode_menu_index, label=f"Режим роботи: {mode}"
        )
        self.status_var.set(
            f"Файлів: {len(dates)} | Остання дата: {latest_date} | Режим: {mode}"
        )
        self._update_save_button()

        if errors:
            messagebox.showwarning(
                "Пропущені файли",
                "Не вдалося прочитати такі файли:\n\n" + "\n".join(errors),
                parent=self.root,
            )
        if not dates:
            messagebox.showwarning(
                "Немає даних",
                "У папці data немає коректних файлів rates_YYYY-MM-DD.json.",
                parent=self.root,
            )

    # Формує список валют з найновішого коректного файла.
    def _load_currency_codes(self, preferred_code: str = "") -> None:
        codes = sorted(
            {
                str(item.get("cc", "")).upper()
                for _date_text, path in self.rate_files
                for item in self.data_by_path.get(path, [])
                if item.get("cc")
            }
        )
        self.currency_combo.configure(values=codes)
        if preferred_code in codes:
            selected = preferred_code
        elif codes:
            selected = codes[0]
        else:
            selected = ""
        self.currency_var.set(selected)
        self.selected_code = selected

    # Завантажує вибрану дату з кешу, не змінюючи поле пошуку.
    def _load_selected_date(self, _event: tk.Event | None = None) -> None:
        self._cancel_rate_edit()
        selected_date = self.date_var.get()
        self.current_file = next(
            (
                path
                for date_text, path in self.rate_files
                if date_text == selected_date
            ),
            "",
        )
        self.current_data = self.data_by_path.get(self.current_file, [])
        self._fill_table()
        self._draw_chart()

    # Перемальовує таблицю з урахуванням пошуку, сортування і змінених рядків.
    def _fill_table(self) -> None:
        for item_id in self.tree.get_children():
            self.tree.delete(item_id)

        query = self.search_var.get().casefold().strip()
        dirty = self.dirty_rows.get(self.current_file, set())
        indices = list(range(len(self.current_data)))
        indices.sort(key=self._sort_key, reverse=self.sort_reverse)
        selected_iid = ""
        desired_code = self.currency_var.get().upper() or self.selected_code

        for index in indices:
            item = self.current_data[index]
            code = str(item.get("cc", ""))
            name = str(item.get("txt", ""))
            if query and query not in code.casefold() and query not in name.casefold():
                continue
            rate = item.get("rate", "")
            try:
                shown_rate = f"{float(rate):.4f}"
            except (TypeError, ValueError):
                shown_rate = str(rate)
            tags = ("changed",) if index in dirty else ()
            row_id = str(index)
            self.tree.insert(
                "", "end", iid=row_id, values=(code, name, shown_rate), tags=tags
            )
            if code.upper() == desired_code:
                selected_iid = row_id

        if selected_iid:
            self.tree.selection_set(selected_iid)
            self.tree.focus(selected_iid)
            self.tree.see(selected_iid)
            self.selected_code = desired_code

    # Повертає ключ сортування для однієї валюти.
    def _sort_key(self, index: int) -> tuple[bool, object]:
        item = self.current_data[index]
        value = item.get(self.sort_column, "")
        if self.sort_column == "rate":
            try:
                return (False, float(value))
            except (TypeError, ValueError):
                return (True, str(value).casefold())
        return (False, str(value).casefold())

    # Змінює напрямок сортування заголовка.
    def _sort_table(self, column: str) -> None:
        if self.sort_column == column:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = column
            self.sort_reverse = False
        self._fill_table()

    def _filter_table(self, *_args: str) -> None:
        self._cancel_rate_edit()
        self._fill_table()

    # Синхронізує вибрану в таблиці валюту з кодом графіка.
    def _table_selection_changed(self, _event: tk.Event | None = None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        try:
            item = self.current_data[int(selection[0])]
        except (ValueError, IndexError):
            return
        code = str(item.get("cc", "")).upper()
        self.selected_code = code
        if code and code != self.currency_var.get().upper():
            self.currency_var.set(code)
            self._draw_chart()

    def _currency_changed(self, _event: tk.Event | None = None) -> None:
        self.selected_code = self.currency_var.get().upper()
        self._fill_table()
        self._draw_chart()

    # Відкриває поле вводу лише для подвійного кліку по колонці курсу.
    def _begin_rate_edit(self, event: tk.Event) -> None:
        row_id = self.tree.identify_row(event.y)
        if not row_id or self.tree.identify_column(event.x) != "#3":
            return
        bounds = self.tree.bbox(row_id, "rate")
        if not bounds:
            return
        self._cancel_rate_edit()
        self.tree.selection_set(row_id)
        self.tree.focus(row_id)
        self.edit_row_id = row_id
        x, y, width, height = bounds
        self.edit_entry = ttk.Entry(self.tree)
        self.edit_entry.place(x=x, y=y, width=width, height=height)
        self.edit_entry.insert(0, self.tree.set(row_id, "rate"))
        self.edit_entry.selection_range(0, "end")
        self.edit_entry.focus_set()
        self.edit_entry.bind("<Return>", self._commit_rate_edit)
        self.edit_entry.bind("<Escape>", self._cancel_edit_event)

    def _cancel_edit_event(self, _event: tk.Event) -> str:
        self._cancel_rate_edit()
        return "break"

    def _cancel_rate_edit(self) -> None:
        if self.edit_entry is not None:
            self.edit_entry.destroy()
            self.edit_entry = None
        self.edit_row_id = ""

    # Перевіряє числове значення і зберігає його в пам'яті до натискання кнопки.
    def _commit_rate_edit(self, _event: tk.Event | None = None) -> str:
        if self.edit_entry is None or not self.edit_row_id:
            return "break"
        try:
            new_rate = float(self.edit_entry.get().replace(",", ".").strip())
        except ValueError:
            messagebox.showerror(
                "Некоректний курс",
                "Введіть коректне числове значення.",
                parent=self.root,
            )
            self.edit_entry.focus_set()
            return "break"
        if not math.isfinite(new_rate) or new_rate <= 0:
            messagebox.showerror(
                "Некоректний курс",
                "Курс має бути скінченним числом, більшим за нуль.",
                parent=self.root,
            )
            self.edit_entry.focus_set()
            return "break"

        try:
            record_index = int(self.edit_row_id)
            record = self.current_data[record_index]
        except (ValueError, IndexError):
            self._cancel_rate_edit()
            return "break"
        old_rate = record.get("rate")
        if self._same_rate(old_rate, new_rate):
            self._cancel_rate_edit()
            return "break"

        record["rate"] = new_rate
        self.dirty_rows.setdefault(self.current_file, set()).add(record_index)
        original_rates = self.original_rates.get(self.current_file, [])
        if record_index < len(original_rates) and self._same_rate(
            original_rates[record_index], new_rate
        ):
            self.dirty_rows[self.current_file].discard(record_index)
            if not self.dirty_rows[self.current_file]:
                self.dirty_rows.pop(self.current_file, None)

        self._cancel_rate_edit()
        self._fill_table()
        self._update_save_button()
        self._draw_chart()
        return "break"

    @staticmethod
    def _same_rate(first: object, second: float) -> bool:
        try:
            return float(first) == second
        except (TypeError, ValueError):
            return False

    # Записує всі незбережені файли, не змінюючи решту полів об'єктів.
    def save_rate(self) -> None:
        self._save_changes(show_message=True)

    def _save_changes(self, show_message: bool) -> bool:
        if self.edit_entry is not None:
            self._commit_rate_edit()
            if self.edit_entry is not None:
                return False
        if not self.dirty_rows:
            self._update_save_button()
            return True

        for path in list(self.dirty_rows):
            records = self.data_by_path.get(path)
            if records is None:
                messagebox.showerror(
                    "Помилка збереження",
                    f"Немає завантажених даних для {os.path.basename(path)}.",
                    parent=self.root,
                )
                return False
            try:
                with open(path, "w", encoding="utf-8") as data_file:
                    json.dump(records, data_file, ensure_ascii=False, indent=2)
                    data_file.write("\n")
            except OSError as error:
                messagebox.showerror(
                    "Помилка збереження",
                    f"Не вдалося записати {os.path.basename(path)}: {error}",
                    parent=self.root,
                )
                return False
            self.dirty_rows.pop(path, None)
            self.original_rates[path] = [item.get("rate") for item in records]

        self._fill_table()
        self._update_save_button()
        self._draw_chart()
        if show_message:
            messagebox.showinfo(
                "Збережено", "Зміни курсу записано у відповідні файли.", parent=self.root
            )
        return True

    def _update_save_button(self) -> None:
        self.save_button.configure(
            state="normal" if self.dirty_rows else "disabled"
        )

    # Збирає спостереження за обраною валютою в хронологічному порядку.
    def _observations(self, code: str) -> list[tuple[str, float]]:
        observations: list[tuple[str, float]] = []
        for date_text, path in reversed(self.rate_files):
            for item in self.data_by_path.get(path, []):
                if str(item.get("cc", "")).upper() != code:
                    continue
                try:
                    rate = float(item["rate"])
                except (KeyError, TypeError, ValueError):
                    break
                if math.isfinite(rate):
                    observations.append((date_text, rate))
                break
        return observations

    # Малює графік, сітку, значення та нечасті підписи дат на білому тлі.
    def _draw_chart(self, _event: tk.Event | None = None) -> None:
        if not hasattr(self, "chart"):
            return
        canvas = self.chart
        canvas.delete("all")
        canvas.configure(background="white")
        width = max(canvas.winfo_width(), 420)
        height = max(canvas.winfo_height(), 200)
        left, right, top, bottom = 68, width - 18, 24, height - 58
        plot_width = max(right - left, 1)
        plot_height = max(bottom - top, 1)

        try:
            points = self._observations(self.currency_var.get().upper())
        except (OSError, ValueError, TypeError) as error:
            canvas.create_text(
                width // 2, height // 2, text=f"Не вдалося побудувати графік: {error}",
                fill="black",
            )
            return
        canvas.create_text(
            right,
            8,
            text=f"Днів із даними: {len(points)}",
            anchor="ne",
            fill="black",
        )
        if not points:
            canvas.create_text(
                width // 2,
                height // 2,
                text="Немає даних для побудови графіка (0 днів).",
                fill="black",
            )
            return

        values = [rate for _date, rate in points]
        minimum, maximum = min(values), max(values)
        if maximum == minimum:
            expansion = abs(minimum) * 0.01 or 0.01
            minimum -= expansion
            maximum += expansion
        value_padding = (maximum - minimum) * 0.05
        low, high = minimum - value_padding, maximum + value_padding

        # Чотири проміжки утворюють п'ять горизонтальних ліній і міток.
        for tick in range(5):
            fraction = tick / 4
            y = bottom - fraction * plot_height
            value = low + fraction * (high - low)
            canvas.create_line(left, y, right, y, fill="#dddddd", width=1)
            canvas.create_text(
                left - 8,
                y,
                text=f"{value:.4f}",
                anchor="e",
                fill="black",
                font=("TkDefaultFont", 9),
            )
        canvas.create_line(left, top, left, bottom, fill="#555555")
        canvas.create_line(left, bottom, right, bottom, fill="#555555")

        if len(points) == 1:
            x = left + plot_width / 2
            y = bottom - ((values[0] - low) / (high - low)) * plot_height
            canvas.create_oval(
                x - 4, y - 4, x + 4, y + 4, fill="#1769aa", outline="#1769aa"
            )
            canvas.create_text(
                x,
                y - 12,
                text=f"{values[0]:.4f}",
                anchor="s",
                fill="black",
            )
            canvas.create_text(
                width // 2,
                height - 12,
                text="Недостатньо даних для лінії (потрібно мінімум 2 дні)",
                fill="black",
            )
        else:
            coordinates: list[float] = []
            locations: list[tuple[float, float]] = []
            last_index = len(points) - 1
            for index, (_date, rate) in enumerate(points):
                x = left + plot_width * index / last_index
                y = bottom - ((rate - low) / (high - low)) * plot_height
                coordinates.extend((x, y))
                locations.append((x, y))
            canvas.create_line(*coordinates, fill="#1769aa", width=2)

            spacing = plot_width / last_index
            label_step = max(1, math.ceil(80 / spacing))
            for index, ((date_text, _rate), (x, _y)) in enumerate(
                zip(points, locations)
            ):
                if index % label_step == 0 or index == last_index:
                    label = datetime.strptime(date_text, "%Y-%m-%d").strftime("%d.%m")
                    canvas.create_text(
                        x,
                        bottom + 16,
                        text=label,
                        anchor="n",
                        fill="black",
                        font=("TkDefaultFont", 8),
                    )

            for x, y in locations:
                canvas.create_oval(
                    x - 3, y - 3, x + 3, y + 3,
                    fill="#1769aa", outline="#1769aa",
                )

            minimum_index = values.index(min(values))
            maximum_index = values.index(max(values))
            min_x, min_y = locations[minimum_index]
            max_x, max_y = locations[maximum_index]
            canvas.create_text(
                min_x,
                min_y + (14 if minimum_index == maximum_index else -10),
                text=f"{values[minimum_index]:.4f}",
                anchor="n" if minimum_index == maximum_index else "s",
                fill="black",
            )
            canvas.create_text(
                max_x,
                max_y - (10 if minimum_index == maximum_index else 10),
                text=f"{values[maximum_index]:.4f}",
                anchor="s",
                fill="black",
            )

    def show_task_one(self) -> None:
        self.notebook.select(self.task_frame)

    # Відхиляє задачі без двох коректних дат і запускає обчислення у фоні.
    def run_calculation(self, operation: str) -> None:
        if self._calculating:
            return
        self._clear_results()
        self.notebook.select(self.results_frame)
        if len(self.rate_files) < 2:
            messagebox.showinfo(
                "Недостатньо даних",
                "Потрібно щонайменше 2 дні даних",
                parent=self.root,
            )
            return
        code = self.currency_var.get().upper()
        if operation != "top" and not code:
            messagebox.showerror(
                "Немає валюти",
                "У файлах даних немає кодів валют для обчислення.",
                parent=self.root,
            )
            return

        self._calculating = True
        for button in self.result_buttons:
            button.configure(state="disabled")

        def worker() -> None:
            result: dict[str, object] | None = None
            error_text = ""
            try:
                if self.demo_mode:
                    result = self._demo_calculation(operation, code)
                else:
                    result = self._run_calc(operation, code)
                if "error" in result:
                    error_text = str(result["error"])
                    result = None
            except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
                error_text = str(error)
            self.root.after(
                0,
                lambda: self._finish_calculation(operation, result, error_text),
            )

        try:
            threading.Thread(target=worker, daemon=True).start()
        except RuntimeError as error:
            self._calculating = False
            for button in self.result_buttons:
                button.configure(state="normal")
            messagebox.showerror(
                "Помилка обчислення",
                f"Не вдалося запустити фонове обчислення: {error}",
                parent=self.root,
            )

    def _clear_results(self) -> None:
        """Очищає результат попередньої задачі перед новим запуском."""
        self._set_result_text("")
        self.top_frame.pack_forget()
        self.result_text.pack(fill="both", expand=True, pady=(4, 0))
        for tree in self.top_trees.values():
            for row_id in tree.get_children():
                tree.delete(row_id)

    def _finish_calculation(
        self,
        operation: str,
        result: dict[str, object] | None,
        error_text: str,
    ) -> None:
        self._calculating = False
        for button in self.result_buttons:
            button.configure(state="normal")
        if error_text:
            messagebox.showerror(
                "Помилка обчислення", error_text, parent=self.root
            )
            return
        if result is None:
            messagebox.showerror(
                "Помилка обчислення", "Не отримано результат.", parent=self.root
            )
            return
        self._show_result(operation, result)
        self.notebook.select(self.results_frame)

    # Запускає calc з погодженими аргументами та перевіряє JSON-відповідь.
    def _run_calc(self, operation: str, code: str) -> dict[str, object]:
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
            raise RuntimeError(
                details or f"calc завершився з кодом {completed.returncode}."
            )
        try:
            result = json.loads(completed.stdout.strip())
        except json.JSONDecodeError as error:
            raise ValueError("calc повернув некоректний JSON.") from error
        if not isinstance(result, dict):
            raise ValueError("calc має повернути JSON-об'єкт.")
        return result

    # Рахує статистику, зміну та топ валют з локальних файлів у демо-режимі.
    def _demo_calculation(self, operation: str, code: str) -> dict[str, object]:
        dated_rates = [
            (date_text, self.data_by_path.get(path, []))
            for date_text, path in reversed(self.rate_files)
        ]
        if operation in ("stats", "change"):
            observations: list[tuple[str, float]] = []
            for date_text, records in dated_rates:
                for item in records:
                    if str(item.get("cc", "")).upper() != code:
                        continue
                    try:
                        rate = float(item["rate"])
                    except (KeyError, TypeError, ValueError):
                        break
                    if math.isfinite(rate):
                        observations.append((date_text, rate))
                    break
            if not observations:
                return {"error": f"Для валюти {code} немає даних."}

            if operation == "stats":
                values = [rate for _date, rate in observations]
                min_date, min_rate = min(observations, key=lambda row: row[1])
                max_date, max_rate = max(observations, key=lambda row: row[1])
                return {
                    "cc": code,
                    "days": len(observations),
                    "avg": round(sum(values) / len(values), 4),
                    "min": round(min_rate, 4),
                    "max": round(max_rate, 4),
                    "min_date": min_date,
                    "max_date": max_date,
                }
            if len(observations) < 2:
                return {"error": f"Для {code} потрібні дані щонайменше за дві дати."}
            from_date, from_rate = observations[0]
            to_date, to_rate = observations[-1]
            if from_rate == 0:
                return {"error": "Неможливо обчислити зміну від нульового курсу."}
            return {
                "cc": code,
                "from_date": from_date,
                "to_date": to_date,
                "from_rate": round(from_rate, 4),
                "to_rate": round(to_rate, 4),
                "change_pct": round((to_rate - from_rate) / from_rate * 100, 2),
            }

        if operation == "top":
            first_date, first_records = dated_rates[0]
            last_date, last_records = dated_rates[-1]
            first = self._rates_by_code(first_records)
            last = self._rates_by_code(last_records)
            changes = [
                {
                    "cc": currency,
                    "change_pct": round(
                        (last[currency] - first[currency])
                        / first[currency]
                        * 100,
                        2,
                    ),
                }
                for currency in first.keys() & last.keys()
                if first[currency] != 0
            ]
            growth = sorted(
                (item for item in changes if item["change_pct"] > 0),
                key=lambda item: (-float(item["change_pct"]), str(item["cc"])),
            )[:5]
            fall = sorted(
                (item for item in changes if item["change_pct"] < 0),
                key=lambda item: (float(item["change_pct"]), str(item["cc"])),
            )[:5]
            return {
                "from_date": first_date,
                "to_date": last_date,
                "growth": growth,
                "fall": fall,
            }
        return {"error": "Невідома задача."}

    @staticmethod
    def _rates_by_code(records: list[dict[str, object]]) -> dict[str, float]:
        result: dict[str, float] = {}
        for item in records:
            code = str(item.get("cc", "")).upper()
            if not code:
                continue
            try:
                rate = float(item["rate"])
            except (KeyError, TypeError, ValueError):
                continue
            if math.isfinite(rate):
                result[code] = rate
        return result

    # Форматує статистику й зміну українською або наповнює таблиці топ-5.
    def _show_result(self, operation: str, result: dict[str, object]) -> None:
        self.top_frame.pack_forget()
        self.result_text.pack(fill="both", expand=True, pady=(4, 0))
        if operation == "stats":
            line = (
                f"Валюта: {result.get('cc', '')} | "
                f"Днів: {result.get('days', '')} | "
                f"Середній: {self._number(result.get('avg'))} | "
                f"Мін: {self._number(result.get('min'))} "
                f"({result.get('min_date', '')}) | "
                f"Макс: {self._number(result.get('max'))} "
                f"({result.get('max_date', '')})"
            )
            self._set_result_text(line)
        elif operation == "change":
            line = (
                f"Валюта: {result.get('cc', '')}\n"
                f"Період: {result.get('from_date', '')} — "
                f"{result.get('to_date', '')}\n"
                f"Початковий курс: {self._number(result.get('from_rate'))}\n"
                f"Кінцевий курс: {self._number(result.get('to_rate'))}\n"
                f"Зміна: {self._number(result.get('change_pct'), 2)}%"
            )
            self._set_result_text(line)
        else:
            self.result_text.pack_forget()
            for key in ("growth", "fall"):
                tree = self.top_trees[key]
                for row_id in tree.get_children():
                    tree.delete(row_id)
                values = result.get(key, [])
                if isinstance(values, list):
                    for item in values:
                        if isinstance(item, dict):
                            tree.insert(
                                "",
                                "end",
                                values=(
                                    item.get("cc", ""),
                                    self._number(item.get("change_pct"), 2),
                                ),
                            )
            self.top_frame.pack(fill="both", expand=True, pady=(4, 0))

    def _set_result_text(self, text: str) -> None:
        self.result_text.configure(state="normal")
        self.result_text.delete("1.0", "end")
        self.result_text.insert("1.0", text)
        self.result_text.configure(state="disabled")

    @staticmethod
    def _number(value: object, digits: int = 4) -> str:
        try:
            return f"{float(value):.{digits}f}"
        except (TypeError, ValueError):
            return str(value)

    def show_about(self) -> None:
        messagebox.showinfo(
            "Про програму",
            "Курси валют НБУ\n"
            "Тема: перегляд курсів і аналіз динаміки валют.\n"
            "Команда: gui.run(data_dir, calc_path)\n"
            "Мови: Python 3 і C#.",
            parent=self.root,
        )

    # Під час закриття дає зберегти, відхилити або скасувати вихід.
    def _close_window(self) -> None:
        if self._calculating:
            messagebox.showinfo(
                "Обчислення триває",
                "Дочекайтеся завершення обчислення перед виходом.",
                parent=self.root,
            )
            return
        if self.edit_entry is not None:
            self._commit_rate_edit()
            if self.edit_entry is not None:
                return
        if self.dirty_rows:
            answer = messagebox.askyesnocancel(
                "Незбережені зміни",
                "Зберегти зміни?",
                parent=self.root,
            )
            if answer is None:
                return
            if answer and not self._save_changes(show_message=False):
                return
        self.root.destroy()


def run(data_dir: str, calc_path: str) -> int:
    """Відкриває головне вікно і повертає код завершення."""
    root = tk.Tk()
    App(root, data_dir, calc_path)
    root.mainloop()
    return 0

"""
Модальные диалоги для настройки параметров операций.

Каждая функция show_*_dialog открывает модальное окно с настройками,
ждёт нажатия пользователем «ОК» или «Отмена» и возвращает либо
готовую операцию (или dict с параметрами для составных операций),
либо None (при отмене).

Архитектурно диалоги — это «потомки» главного окна; настройки
получаются через виджеты ввода, валидация — на уровне __init__
самих операций (см. core/operations/*).
"""
import os
from typing import Callable, List, Optional, Tuple

import customtkinter as ctk

from core.operations import (
    FadeOperation,
    NormalizeOperation,
    TrimOperation,
)
from ui.ui_utils import PADDING_LARGE, PADDING_MEDIUM, PADDING_SMALL


# =========================================================================
# Базовый класс для всех диалогов
# =========================================================================
class _OperationDialog(ctk.CTkToplevel):
    """
    Базовый класс модального диалога настройки операции.

    Подклассы заполняют _build_form() полями ввода и реализуют
    _build_operation() для создания операции из значений полей.
    """

    # Подклассы могут переопределить размер
    DEFAULT_GEOMETRY = "440x340"

    def __init__(self, parent, title: str):
        super().__init__(parent)
        self.title(title)
        self.geometry(self.DEFAULT_GEOMETRY)
        self.resizable(False, False)

        # Делаем модальным относительно главного окна
        self.transient(parent)
        self.grab_set()

        # Результат — операция, dict или None при отмене
        self._result: Optional[object] = None

        # Контейнер для полей формы
        self._form_frame = ctk.CTkFrame(self, fg_color="transparent")
        self._form_frame.pack(
            fill="both", expand=True,
            padx=PADDING_LARGE, pady=PADDING_LARGE,
        )

        # Контейнер для кнопок ОК/Отмена
        buttons_frame = ctk.CTkFrame(self, fg_color="transparent")
        buttons_frame.pack(fill="x", padx=PADDING_LARGE, pady=(0, PADDING_LARGE))

        cancel_btn = ctk.CTkButton(
            buttons_frame, text="Отмена", width=100,
            command=self._on_cancel,
        )
        cancel_btn.pack(side="right", padx=(PADDING_SMALL, 0))

        ok_btn = ctk.CTkButton(
            buttons_frame, text="OK", width=100,
            command=self._on_ok,
        )
        ok_btn.pack(side="right")

        # Сообщение об ошибке валидации (изначально скрыто).
        # wraplength нужен, чтобы длинный текст переносился на следующую
        # строку, а не уходил за пределы окна. Значение подобрано под
        # минимальную ширину диалогов (440 px); более широкие просто
        # тянут текст в одну линию.
        self._error_label = ctk.CTkLabel(
            self, text="",
            text_color="#ff6666",
            font=ctk.CTkFont(size=11),
            wraplength=400,
            justify="left",
        )
        self._error_label.pack(side="bottom", before=buttons_frame)

        # Подклассы заполняют форму
        self._build_form(self._form_frame)

    def _build_form(self, parent) -> None:
        """Создать поля формы (переопределяется в подклассах)."""
        raise NotImplementedError

    def _build_operation(self):
        """
        Создать операцию из значений полей формы.

        Должен вернуть готовую AudioOperation либо выбросить ValueError
        с понятным сообщением, если значения некорректны.
        """
        raise NotImplementedError

    def _on_ok(self) -> None:
        """Попытка собрать операцию и закрыть диалог."""
        try:
            self._result = self._build_operation()
            self.destroy()
        except (ValueError, TypeError) as e:
            # Сообщения, которые подклассы поднимают сами (валидация формы),
            # уже отформатированы по-человечески. Если же ValueError утёк
            # из конструктора операции — формат у него технический;
            # на этот случай мы стараемся валидировать заранее, чтобы
            # сюда добирались только понятные тексты.
            self._error_label.configure(text=str(e))

    def _on_cancel(self) -> None:
        """Закрыть диалог без сохранения."""
        self._result = None
        self.destroy()

    def get_result(self):
        """Дождаться закрытия диалога и вернуть результат."""
        self.wait_window()
        return self._result


# =========================================================================
# Диалог обрезки
# =========================================================================
class _TrimDialog(_OperationDialog):
    """
    Диалог обрезки: пара ползунков + поля ввода в секундах.

    Ползунки и числовые поля связаны двунаправленно: движение ползунка
    обновляет поле, ввод в поле — двигает ползунок (по уходу фокуса
    или нажатию Enter).
    """

    DEFAULT_GEOMETRY = "520x360"

    def __init__(self, parent, total_duration: float):
        # Сохраняем длительность файла — определяет диапазон ползунков
        self._total_duration = max(0.0, float(total_duration))
        # Виджеты создаём в _build_form
        self._t_start_var: Optional[ctk.DoubleVar] = None
        self._t_end_var: Optional[ctk.DoubleVar] = None
        self._t_start_entry: Optional[ctk.CTkEntry] = None
        self._t_end_entry: Optional[ctk.CTkEntry] = None
        self._t_start_slider: Optional[ctk.CTkSlider] = None
        self._t_end_slider: Optional[ctk.CTkSlider] = None
        # Флаг, чтобы избежать рекурсивных обновлений между слайдером и Entry
        self._suspend_sync = False
        super().__init__(parent, title="Обрезка по таймкодам")

    def _build_form(self, parent) -> None:
        description = ctk.CTkLabel(
            parent,
            text=(
                f"Длительность трека: {_format_timecode(self._total_duration)}\n"
                "Передвиньте ползунки или впишите значения в формате\n"
                "ММ:СС (либо просто число секунд). Поля и ползунки связаны."
            ),
            wraplength=460,
            justify="left",
        )
        description.pack(anchor="w", pady=(0, PADDING_MEDIUM))

        # Граничные значения и стартовые позиции
        max_seconds = self._total_duration if self._total_duration > 0 else 1.0
        default_end = max_seconds

        self._t_start_var = ctk.DoubleVar(value=0.0)
        self._t_end_var = ctk.DoubleVar(value=default_end)

        # --- Строка «Начало» ---
        start_label = ctk.CTkLabel(parent, text="Начало:", anchor="w")
        start_label.pack(fill="x", pady=(PADDING_SMALL, 0))

        start_row = ctk.CTkFrame(parent, fg_color="transparent")
        start_row.pack(fill="x", pady=(0, PADDING_SMALL))

        self._t_start_slider = ctk.CTkSlider(
            start_row, from_=0.0, to=max_seconds,
            number_of_steps=max(int(max_seconds * 100), 1),
            variable=self._t_start_var,
            command=self._on_start_slider_changed,
        )
        self._t_start_slider.pack(side="left", fill="x", expand=True, padx=(0, PADDING_MEDIUM))

        self._t_start_entry = ctk.CTkEntry(start_row, width=90)
        self._t_start_entry.insert(0, _format_timecode(0.0))
        self._t_start_entry.pack(side="left")
        self._t_start_entry.bind("<FocusOut>", self._on_start_entry_changed)
        self._t_start_entry.bind("<Return>", self._on_start_entry_changed)

        # --- Строка «Конец» ---
        end_label = ctk.CTkLabel(parent, text="Конец:", anchor="w")
        end_label.pack(fill="x", pady=(PADDING_MEDIUM, 0))

        end_row = ctk.CTkFrame(parent, fg_color="transparent")
        end_row.pack(fill="x", pady=(0, PADDING_SMALL))

        self._t_end_slider = ctk.CTkSlider(
            end_row, from_=0.0, to=max_seconds,
            number_of_steps=max(int(max_seconds * 100), 1),
            variable=self._t_end_var,
            command=self._on_end_slider_changed,
        )
        self._t_end_slider.pack(side="left", fill="x", expand=True, padx=(0, PADDING_MEDIUM))

        self._t_end_entry = ctk.CTkEntry(end_row, width=90)
        self._t_end_entry.insert(0, _format_timecode(default_end))
        self._t_end_entry.pack(side="left")
        self._t_end_entry.bind("<FocusOut>", self._on_end_entry_changed)
        self._t_end_entry.bind("<Return>", self._on_end_entry_changed)

    # ----- Синхронизация ползунков и полей -----

    def _on_start_slider_changed(self, value: float) -> None:
        if self._suspend_sync:
            return
        self._suspend_sync = True
        try:
            self._t_start_entry.delete(0, "end")
            self._t_start_entry.insert(0, _format_timecode(value))
        finally:
            self._suspend_sync = False

    def _on_end_slider_changed(self, value: float) -> None:
        if self._suspend_sync:
            return
        self._suspend_sync = True
        try:
            self._t_end_entry.delete(0, "end")
            self._t_end_entry.insert(0, _format_timecode(value))
        finally:
            self._suspend_sync = False

    def _on_start_entry_changed(self, _event=None) -> None:
        if self._suspend_sync:
            return
        try:
            value = _parse_timecode(self._t_start_entry.get(), field_name="Начало")
        except ValueError:
            return
        # Клиппинг в допустимый диапазон ползунка
        value = max(0.0, min(value, self._total_duration or value))
        self._suspend_sync = True
        try:
            self._t_start_var.set(value)
        finally:
            self._suspend_sync = False

    def _on_end_entry_changed(self, _event=None) -> None:
        if self._suspend_sync:
            return
        try:
            value = _parse_timecode(self._t_end_entry.get(), field_name="Конец")
        except ValueError:
            return
        value = max(0.0, min(value, self._total_duration or value))
        self._suspend_sync = True
        try:
            self._t_end_var.set(value)
        finally:
            self._suspend_sync = False

    def _build_operation(self) -> TrimOperation:
        # На случай, если пользователь не «коммитил» правку Entry
        # (не убирал фокус), берём актуальные значения прямо из полей.
        t_start = _parse_timecode(self._t_start_entry.get(), field_name="Начало")
        t_end = _parse_timecode(self._t_end_entry.get(), field_name="Конец")

        # Валидация по-человечески: сообщения адресованы не программисту,
        # а пользователю, поэтому без имён переменных и без значений.
        if t_start < 0:
            raise ValueError("Время начала не может быть отрицательным.")
        if t_end <= t_start:
            raise ValueError("Конец фрагмента должен быть позже начала.")
        if self._total_duration > 0 and t_end > self._total_duration + 1e-6:
            raise ValueError(
                "Конец фрагмента выходит за длительность трека "
                f"({_format_seconds(self._total_duration)} с)."
            )

        return TrimOperation(t_start=t_start, t_end=t_end)


def show_trim_dialog(parent, total_duration: float = 0.0) -> Optional[TrimOperation]:
    """
    Открыть диалог обрезки. Возвращает операцию или None при отмене.

    :param parent: родительское окно (для модальности)
    :param total_duration: длительность текущего трека в секундах —
                           определяет диапазон ползунков
    """
    return _TrimDialog(parent, total_duration=total_duration).get_result()


# =========================================================================
# Диалог fade (плавное нарастание/затухание)
# =========================================================================

# Человекочитаемые подписи для меню. В value-объекте операции
# (FadeOperation) используются исходные english-константы.
_FADE_DIRECTION_OPTIONS = [
    ("В начале (плавное нарастание)", "in"),
    ("В конце (плавное затухание)",   "out"),
]

# Огибающие — описание словами вместо математических терминов.
# Линейная: громкость растёт/падает равномерно.
# Квадратичная: рост/падение медленнее в начале и быстрее ближе к концу
# — на слух воспринимается «мягче», подходит для музыки.
_FADE_ENVELOPE_OPTIONS = [
    ("Равномерная (линейная)",          "linear"),
    ("Мягкая, для музыки (квадратичная)", "quadratic"),
]


class _FadeDialog(_OperationDialog):
    DEFAULT_GEOMETRY = "520x400"

    def __init__(self, parent, total_duration: float = 0.0):
        # Длительность трека — для верхней границы поля и валидации
        self._total_duration = max(0.0, float(total_duration))
        self._duration_entry: Optional[ctk.CTkEntry] = None
        self._direction_var: Optional[ctk.StringVar] = None
        self._envelope_var: Optional[ctk.StringVar] = None
        super().__init__(parent, title="Плавное нарастание / затухание")

    def _build_form(self, parent) -> None:
        # В описание подмешиваем длительность трека, чтобы пользователь
        # сразу видел разумные границы и не вводил, скажем, 60 секунд
        # для трёхсекундного файла.
        duration_hint = (
            f"Длительность трека: {_format_timecode(self._total_duration)}"
            if self._total_duration > 0
            else "Длительность трека неизвестна."
        )
        description = ctk.CTkLabel(
            parent,
            text=(
                f"{duration_hint}\n\n"
                "Применить плавное нарастание (fade-in) в начале или\n"
                "плавное затухание (fade-out) в конце трека.\n\n"
                "Огибающая управляет тем, как изменяется громкость:\n"
                "• «Равномерная» — линейный рост/спад по времени.\n"
                "• «Мягкая» — параболический спад: меняется медленнее\n"
                "  в начале и быстрее в конце, удобно для музыки."
            ),
            wraplength=460,
            justify="left",
        )
        description.pack(anchor="w", pady=(0, PADDING_MEDIUM))

        # Длительность
        row1 = ctk.CTkFrame(parent, fg_color="transparent")
        row1.pack(fill="x", pady=PADDING_SMALL)
        ctk.CTkLabel(row1, text="Длительность (с):", width=180, anchor="w").pack(side="left")
        self._duration_entry = ctk.CTkEntry(row1)
        self._duration_entry.insert(0, "1.0")
        self._duration_entry.pack(side="left", fill="x", expand=True)

        # Направление: где применять fade
        direction_labels = [label for label, _ in _FADE_DIRECTION_OPTIONS]
        row2 = ctk.CTkFrame(parent, fg_color="transparent")
        row2.pack(fill="x", pady=PADDING_SMALL)
        ctk.CTkLabel(row2, text="Где применить:", width=180, anchor="w").pack(side="left")
        self._direction_var = ctk.StringVar(value=direction_labels[0])
        direction_menu = ctk.CTkOptionMenu(
            row2,
            values=direction_labels,
            variable=self._direction_var,
        )
        direction_menu.pack(side="left", fill="x", expand=True)

        # Огибающая: как именно меняется громкость
        envelope_labels = [label for label, _ in _FADE_ENVELOPE_OPTIONS]
        row3 = ctk.CTkFrame(parent, fg_color="transparent")
        row3.pack(fill="x", pady=PADDING_SMALL)
        ctk.CTkLabel(row3, text="Форма огибающей:", width=180, anchor="w").pack(side="left")
        self._envelope_var = ctk.StringVar(value=envelope_labels[0])
        envelope_menu = ctk.CTkOptionMenu(
            row3,
            values=envelope_labels,
            variable=self._envelope_var,
        )
        envelope_menu.pack(side="left", fill="x", expand=True)

    def _build_operation(self) -> FadeOperation:
        duration = _parse_seconds(
            self._duration_entry.get(), field_name="Длительность",
        )
        if duration <= 0:
            raise ValueError("Длительность fade должна быть больше нуля.")
        if self._total_duration > 0 and duration > self._total_duration + 1e-6:
            raise ValueError(
                "Длительность fade больше самого трека "
                f"({_format_timecode(self._total_duration)})."
            )
        direction = _label_to_value(_FADE_DIRECTION_OPTIONS, self._direction_var.get())
        envelope = _label_to_value(_FADE_ENVELOPE_OPTIONS, self._envelope_var.get())
        return FadeOperation(
            duration_seconds=duration,
            direction=direction,
            envelope=envelope,
        )


def _label_to_value(options: List[Tuple[str, str]], label: str) -> str:
    """Преобразовать видимую подпись меню обратно в internal-значение."""
    for opt_label, opt_value in options:
        if opt_label == label:
            return opt_value
    # На случай рассинхронизации — возвращаем первый вариант
    return options[0][1]


def _parse_seconds(raw: str, field_name: str) -> float:
    """
    Безопасно распарсить число секунд из поля ввода.

    Допускает запятую вместо точки и пробелы по краям. При ошибке
    парсинга бросает ValueError с понятной формулировкой —
    без programmer-style текста вроде «could not convert string to float».
    """
    text = (raw or "").strip().replace(",", ".")
    if not text:
        raise ValueError(f"Заполните поле «{field_name}».")
    try:
        return float(text)
    except ValueError:
        raise ValueError(
            f"В поле «{field_name}» должно быть число секунд "
            "(например, 1.5)."
        )


def _format_seconds(value: float, max_len: int = 14) -> str:
    """
    Отформатировать число секунд для вставки в текст ошибки.

    Если пользователь вводит, например, 999999999999.99 — стандартный
    `:.2f` выдаёт строку из десятков символов, и сообщение об ошибке
    выезжает за пределы окна. Здесь обрезаем такие монстры по длине
    и дописываем многоточие, чтобы текст оставался компактным и
    читался целиком. Бесконечности и NaN отдельно подписываем.
    """
    import math
    if math.isnan(value):
        return "не число"
    if math.isinf(value):
        return "слишком большое"
    text = f"{value:.2f}"
    if len(text) > max_len:
        return text[: max_len - 1] + "…"
    return text


def _parse_timecode(raw: str, field_name: str) -> float:
    """
    Распарсить таймкод из поля ввода в число секунд.

    Понимает формат MM:SS (например, «1:45» → 105.0); допускается
    дробная часть секунд: «1:45.5» → 105.5. Если двоеточия в строке
    нет — значение трактуется как число секунд и передаётся в
    _parse_seconds (обратная совместимость со старым вводом). Запятая
    принимается как десятичный разделитель. При некорректном вводе
    бросает ValueError с человекочитаемым сообщением.
    """
    text = (raw or "").strip().replace(",", ".")
    if not text:
        raise ValueError(f"Заполните поле «{field_name}».")
    if ":" not in text:
        # Двоеточия нет — это обычное число секунд (прежнее поведение).
        return _parse_seconds(raw, field_name)

    bad_format = ValueError(
        f"Поле «{field_name}» должно быть числом секунд "
        "или таймкодом MM:SS."
    )
    parts = text.split(":")
    if len(parts) != 2:
        raise bad_format
    minutes_text, seconds_text = parts
    try:
        minutes = int(minutes_text)
        seconds = float(seconds_text)
    except ValueError:
        raise bad_format
    if minutes < 0 or seconds < 0 or seconds >= 60:
        raise bad_format
    return minutes * 60 + seconds


def _format_timecode(seconds: float) -> str:
    """
    Отформатировать число секунд в таймкод вида MM:SS.

    Например, 105.0 → «01:45». Если дробная часть существенная
    (>= 0.05 с), добавляются десятые доли: 105.5 → «01:45.5».
    Бесконечности, NaN и неправдоподобно большие значения
    подписываются словами — по той же логике, что в _format_seconds.
    """
    import math
    if math.isnan(seconds):
        return "не число"
    if math.isinf(seconds):
        return "слишком большое"

    total = max(0.0, float(seconds))
    # Считаем всё в целых десятых долях секунды — так нет артефактов
    # округления и переноса (например, 0.96 с корректно даёт «01:46»).
    total_tenths = int(round(total * 10))
    minutes = total_tenths // 600
    if minutes > 9999:
        return "слишком большое"
    rem_tenths = total_tenths % 600
    whole_seconds = rem_tenths // 10
    tenth = rem_tenths % 10

    base = f"{minutes:02d}:{whole_seconds:02d}"
    # Десятые показываем только при существенной дробной части,
    # чтобы float-шум не давал бессмысленный «.0».
    if tenth != 0 and (total - int(total)) >= 0.05:
        base += f".{tenth}"
    return base


def show_fade_dialog(parent, total_duration: float = 0.0) -> Optional[FadeOperation]:
    """
    Открыть диалог fade-операции. Возвращает операцию или None при отмене.

    :param parent: родительское окно (для модальности)
    :param total_duration: длительность текущего трека в секундах — нужна,
                           чтобы не дать пользователю задать fade длиннее
                           самого файла
    """
    return _FadeDialog(parent, total_duration=total_duration).get_result()


# =========================================================================
# Диалог нормализации
# =========================================================================
class _NormalizeDialog(_OperationDialog):
    def __init__(self, parent):
        self._target_entry: Optional[ctk.CTkEntry] = None
        super().__init__(parent, title="Нормализация громкости")

    def _build_form(self, parent) -> None:
        description = ctk.CTkLabel(
            parent,
            text=(
                "Пиковая нормализация: сэмплы будут масштабированы\n"
                "до указанного процента от максимума.\n\n"
                "По умолчанию 0.95 — оставляет запас 5% на возможный\n"
                "клиппинг при последующей конвертации."
            ),
            wraplength=400,
            justify="left",
        )
        description.pack(anchor="w", pady=(0, PADDING_MEDIUM))

        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=PADDING_SMALL)
        ctk.CTkLabel(
            row, text="Целевой пик (0–1):",
            width=160, anchor="w",
        ).pack(side="left")
        self._target_entry = ctk.CTkEntry(row)
        self._target_entry.insert(0, "0.95")
        self._target_entry.pack(side="left", fill="x", expand=True)

    def _build_operation(self) -> NormalizeOperation:
        raw = (self._target_entry.get() or "").strip().replace(",", ".")
        if not raw:
            raise ValueError("Заполните целевой пик.")
        try:
            target = float(raw)
        except ValueError:
            raise ValueError(
                "Целевой пик должен быть числом от 0 до 1 (например, 0.95)."
            )
        if not 0.0 < target <= 1.0:
            raise ValueError(
                "Целевой пик должен быть в диапазоне от 0 до 1 "
                "(например, 0.95)."
            )
        return NormalizeOperation(target_ratio=target)


def show_normalize_dialog(parent) -> Optional[NormalizeOperation]:
    """Открыть диалог нормализации."""
    return _NormalizeDialog(parent).get_result()


# =========================================================================
# Диалог склейки с кроссфейдом
# =========================================================================

_CROSSFADE_MODE_OPTIONS = [
    ("Линейная (продолжение мелодии)",        "linear"),
    ("Равной мощности (разные источники)",    "equal_power"),
]


class _CrossfadeDialog(_OperationDialog):
    """
    Диалог настройки склейки с кроссфейдом.

    Помимо длительности и модели позволяет выбрать, какие именно
    файлы из списка участвуют в склейке и в каком порядке. Слева
    показан список «доступно», справа — «к склейке». Кнопки
    переносят выделение между списками и переупорядочивают порядок.
    """

    DEFAULT_GEOMETRY = "680x520"

    def __init__(
        self,
        parent,
        available_files: List[Tuple[str, str]],
        preselected_paths: List[str],
        get_duration: Optional[Callable[[str], float]] = None,
    ):
        """
        :param available_files: пары (path, display_name) для всех файлов
                                из списка главного окна
        :param preselected_paths: пути, которые надо изначально положить
                                  в правый список (например, текущий выбранный)
        :param get_duration: коллбек, возвращающий длительность файла
                             по пути в секундах. Используется для
                             валидации длительности кроссфейда против
                             самого короткого выбранного трека прямо
                             в диалоге (без выскакивающих окошек,
                             с сохранением выбора пользователя).
        """
        # available_files может содержать дубликаты по path только если
        # пользователь как-то их туда внёс — в FileListPanel это не
        # допускается, но защищаемся уникальной map.
        self._available: List[Tuple[str, str]] = list(available_files)
        self._preselected: List[str] = list(preselected_paths)
        self._get_duration = get_duration

        # Виджеты
        self._available_listbox = None
        self._selected_listbox = None
        self._duration_entry: Optional[ctk.CTkEntry] = None
        self._mode_var: Optional[ctk.StringVar] = None

        # path → display_name, для быстрого восстановления подписей
        self._path_to_display = {path: name for path, name in self._available}

        super().__init__(parent, title="Склейка с кроссфейдом")

    def _build_form(self, parent) -> None:
        import tkinter as tk  # localized import — используется только здесь

        description = ctk.CTkLabel(
            parent,
            text=(
                "Выберите файлы для склейки и порядок их следования.\n"
                "Слева — доступные файлы из списка, справа — те, что будут "
                "склеены сверху вниз. Минимум 2 файла справа."
            ),
            wraplength=620,
            justify="left",
        )
        description.pack(anchor="w", pady=(0, PADDING_MEDIUM))

        # Две колонки со списками + центральная колонка с кнопками
        lists_row = ctk.CTkFrame(parent, fg_color="transparent")
        lists_row.pack(fill="both", expand=True, pady=(0, PADDING_MEDIUM))

        # Списки tk.Listbox — у customtkinter нет своего listbox-виджета,
        # потому используем стандартный, со стилем под тёмную тему.
        listbox_kwargs = dict(
            bg="#2b2b2b",
            fg="#ffffff",
            selectbackground="#1f6aa5",
            selectforeground="#ffffff",
            font=("Segoe UI", 10),
            relief="flat",
            highlightthickness=0,
            activestyle="none",
            exportselection=False,  # не терять выделение при выборе в соседнем списке
            height=10,
        )

        # Левый список — доступные файлы
        left_col = ctk.CTkFrame(lists_row, fg_color="transparent")
        left_col.pack(side="left", fill="both", expand=True)
        ctk.CTkLabel(left_col, text="Доступные", anchor="w").pack(anchor="w")
        self._available_listbox = tk.Listbox(left_col, **listbox_kwargs)
        self._available_listbox.pack(fill="both", expand=True)

        # Центральная колонка — кнопки управления
        mid_col = ctk.CTkFrame(lists_row, fg_color="transparent")
        mid_col.pack(side="left", padx=PADDING_MEDIUM)
        # Кнопки добавления/удаления и переупорядочивания.
        # ASCII-стрелки вместо unicode — надёжно работает в любом шрифте.
        ctk.CTkButton(mid_col, text=">>", width=60,
                      command=self._on_add).pack(pady=(20, 4))
        ctk.CTkButton(mid_col, text="<<", width=60,
                      command=self._on_remove).pack(pady=4)
        ctk.CTkLabel(mid_col, text="").pack(pady=4)  # разделитель
        ctk.CTkButton(mid_col, text="Вверх", width=60,
                      command=self._on_move_up).pack(pady=4)
        ctk.CTkButton(mid_col, text="Вниз", width=60,
                      command=self._on_move_down).pack(pady=4)

        # Правый список — порядок склейки
        right_col = ctk.CTkFrame(lists_row, fg_color="transparent")
        right_col.pack(side="left", fill="both", expand=True)
        ctk.CTkLabel(right_col, text="К склейке (сверху вниз)", anchor="w").pack(anchor="w")
        self._selected_listbox = tk.Listbox(right_col, **listbox_kwargs)
        self._selected_listbox.pack(fill="both", expand=True)

        # Параметры склейки внизу
        params_row = ctk.CTkFrame(parent, fg_color="transparent")
        params_row.pack(fill="x", pady=(PADDING_MEDIUM, 0))

        ctk.CTkLabel(params_row, text="Кроссфейд (с):", width=130, anchor="w").pack(side="left")
        self._duration_entry = ctk.CTkEntry(params_row, width=80)
        self._duration_entry.insert(0, "1.0")
        self._duration_entry.pack(side="left", padx=(0, PADDING_LARGE))

        mode_labels = [label for label, _ in _CROSSFADE_MODE_OPTIONS]
        ctk.CTkLabel(params_row, text="Модель:", width=80, anchor="w").pack(side="left")
        self._mode_var = ctk.StringVar(value=mode_labels[0])
        ctk.CTkOptionMenu(
            params_row,
            values=mode_labels,
            variable=self._mode_var,
        ).pack(side="left", fill="x", expand=True)

        self._populate_initial()

    # ----- Управление списками -----

    def _populate_initial(self) -> None:
        """Разложить файлы по двум спискам с учётом preselected."""
        preselected_set = set(self._preselected)
        # Правый список — в порядке preselected
        for path in self._preselected:
            if path in self._path_to_display:
                self._selected_listbox.insert(
                    "end", self._path_to_display[path],
                )
        # Левый список — всё, чего нет в preselected, в порядке available
        self._available_paths_view: List[str] = []
        self._selected_paths_view: List[str] = list(self._preselected)
        for path, display in self._available:
            if path not in preselected_set:
                self._available_listbox.insert("end", display)
                self._available_paths_view.append(path)

    def _on_add(self) -> None:
        """Переместить выделение из левого списка в правый."""
        selection = self._available_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        path = self._available_paths_view.pop(index)
        self._available_listbox.delete(index)
        self._selected_listbox.insert("end", self._path_to_display[path])
        self._selected_paths_view.append(path)

    def _on_remove(self) -> None:
        """Переместить выделение из правого списка в левый."""
        selection = self._selected_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        path = self._selected_paths_view.pop(index)
        self._selected_listbox.delete(index)
        self._available_listbox.insert("end", self._path_to_display[path])
        self._available_paths_view.append(path)

    def _on_move_up(self) -> None:
        """Поднять выделенный элемент в правом списке на одну позицию."""
        selection = self._selected_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        if index == 0:
            return
        self._swap_in_selected(index, index - 1)

    def _on_move_down(self) -> None:
        """Опустить выделенный элемент в правом списке на одну позицию."""
        selection = self._selected_listbox.curselection()
        if not selection:
            return
        index = selection[0]
        if index >= len(self._selected_paths_view) - 1:
            return
        self._swap_in_selected(index, index + 1)

    def _swap_in_selected(self, a: int, b: int) -> None:
        paths = self._selected_paths_view
        paths[a], paths[b] = paths[b], paths[a]
        self._selected_listbox.delete(0, "end")
        for path in paths:
            self._selected_listbox.insert("end", self._path_to_display[path])
        self._selected_listbox.selection_clear(0, "end")
        self._selected_listbox.selection_set(b)
        self._selected_listbox.activate(b)

    def _build_operation(self) -> dict:
        """
        Вернуть dict с параметрами и упорядоченным списком путей.

        Главное окно дальше прочитает файлы и создаст CrossfadeJoinOperation.
        """
        if len(self._selected_paths_view) < 2:
            raise ValueError(
                "Для склейки добавьте в правый список как минимум два файла."
            )

        duration = _parse_seconds(
            self._duration_entry.get(), field_name="Кроссфейд",
        )
        if duration <= 0:
            raise ValueError("Длительность кроссфейда должна быть больше нуля.")

        # Проверка длительности кроссфейда против реальных длин файлов.
        # Делается здесь, а не в главном окне, чтобы при ошибке остаться
        # в диалоге и сохранить выбор треков и порядок — пользователь
        # просто меняет число и снова жмёт OK.
        if self._get_duration is not None:
            try:
                durations = [
                    self._get_duration(p) for p in self._selected_paths_view
                ]
            except Exception as error:
                # Сообщение читать пользователю, поэтому без stacktrace
                raise ValueError(
                    f"Не удалось прочитать один из файлов: {error}"
                )
            min_dur = min(durations)
            if duration > min_dur + 1e-6:
                raise ValueError(
                    f"Длительность кроссфейда ({_format_seconds(duration)} с) "
                    f"больше самого короткого выбранного трека "
                    f"({_format_timecode(min_dur)}). Уменьшите длительность."
                )

        mode = _label_to_value(_CROSSFADE_MODE_OPTIONS, self._mode_var.get())
        return {
            "kind": "crossfade",
            "ordered_paths": list(self._selected_paths_view),
            "crossfade_seconds": duration,
            "mode": mode,
        }


def show_crossfade_dialog(
    parent,
    available_files: List[Tuple[str, str]],
    preselected_paths: List[str],
    get_duration: Optional[Callable[[str], float]] = None,
):
    """
    Открыть диалог склейки.

    :param available_files: пары (path, display_name) — все файлы из списка
    :param preselected_paths: пути, которые сразу попадут в «к склейке»
                              (обычно — текущий выбранный файл)
    :param get_duration: коллбек path → длительность в секундах. Если задан,
                         диалог сам валидирует длительность кроссфейда
                         против самого короткого выбранного трека.
    :return: dict с ключами kind/ordered_paths/crossfade_seconds/mode,
             либо None при отмене
    """
    return _CrossfadeDialog(
        parent,
        available_files=available_files,
        preselected_paths=preselected_paths,
        get_duration=get_duration,
    ).get_result()


# =========================================================================
# Диалог выбора формата для конвертации
# =========================================================================
class _ConvertDialog(_OperationDialog):
    # Доступные значения битрейта для сжатых форматов, кбит/с
    _BITRATE_VALUES = ["128", "192", "256", "320"]
    # Форматы, для которых битрейт имеет смысл (сжатые)
    _COMPRESSED = ("mp3", "ogg")

    def __init__(self, parent):
        self._format_var: Optional[ctk.StringVar] = None
        self._bitrate_var: Optional[ctk.StringVar] = None
        self._bitrate_menu: Optional[ctk.CTkOptionMenu] = None
        self._bitrate_label: Optional[ctk.CTkLabel] = None
        # Исходный цвет подписи битрейта — чтобы вернуть его при включении
        self._bitrate_label_color = None
        super().__init__(parent, title="Конвертация формата")

    def _build_form(self, parent) -> None:
        description = ctk.CTkLabel(
            parent,
            text=(
                "Выберите формат, в который будет конвертирован файл.\n"
                "Метаданные перенесутся автоматически. Файл при этом\n"
                "не сохраняется — нажмите «Сохранить» после конвертации."
            ),
            wraplength=400,
            justify="left",
        )
        description.pack(anchor="w", pady=(0, PADDING_MEDIUM))

        # --- Формат ---
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=PADDING_SMALL)
        ctk.CTkLabel(row, text="Формат:", width=140, anchor="w").pack(side="left")
        self._format_var = ctk.StringVar(value="mp3")
        format_menu = ctk.CTkOptionMenu(
            row,
            values=["wav", "mp3", "ogg"],
            variable=self._format_var,
            command=self._on_format_changed,
        )
        format_menu.pack(side="left", fill="x", expand=True)

        # --- Битрейт (только для сжатых форматов) ---
        bitrate_row = ctk.CTkFrame(parent, fg_color="transparent")
        bitrate_row.pack(fill="x", pady=PADDING_SMALL)
        self._bitrate_label = ctk.CTkLabel(
            bitrate_row, text="Битрейт (кбит/с):", width=140, anchor="w",
        )
        self._bitrate_label.pack(side="left")
        # Запоминаем штатный цвет подписи, чтобы корректно гасить/возвращать
        self._bitrate_label_color = self._bitrate_label.cget("text_color")
        self._bitrate_var = ctk.StringVar(value="192")
        self._bitrate_menu = ctk.CTkOptionMenu(
            bitrate_row,
            values=self._BITRATE_VALUES,
            variable=self._bitrate_var,
        )
        self._bitrate_menu.pack(side="left", fill="x", expand=True)

        # Привести доступность поля битрейта к стартовому формату
        self._update_bitrate_state(self._format_var.get())

    def _on_format_changed(self, value: str) -> None:
        """Обновить доступность поля битрейта при смене формата."""
        self._update_bitrate_state(value)

    def _update_bitrate_state(self, fmt: str) -> None:
        """
        Включить поле битрейта для сжатых форматов (mp3, ogg) и
        деактивировать для wav, где битрейт неприменим.
        """
        is_compressed = fmt in self._COMPRESSED
        self._bitrate_menu.configure(
            state="normal" if is_compressed else "disabled",
        )
        # Подпись гасим серым, когда поле неактивно
        self._bitrate_label.configure(
            text_color=self._bitrate_label_color if is_compressed else "gray",
        )

    def _build_operation(self) -> dict:
        """Главное окно знает целевой путь и создаст операцию."""
        return {
            "kind": "convert",
            "target_format": self._format_var.get(),
            # Битрейт в кбит/с (int). Для wav будет проигнорирован операцией.
            "bitrate": int(self._bitrate_var.get()),
        }


def show_convert_dialog(parent):
    """Открыть диалог конвертации. Возвращает dict-описание или None."""
    return _ConvertDialog(parent).get_result()

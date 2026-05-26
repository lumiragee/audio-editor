"""
Панель выбора и настройки операций (правая часть, нижняя половина).

Содержит кнопки запуска каждой из реализованных операций редактирования.
При клике открывает диалог настройки параметров (если он нужен),
затем формирует операцию (или dict-описание) и вызывает коллбек
on_operation_requested, переданный из главного окна.

Сами файлы здесь не открываются и не сохраняются — это делает MainWindow.
Панель только готовит «заявку» на операцию.
"""
from typing import Callable, List, Optional, Tuple

import customtkinter as ctk

from ui.dialogs import (
    show_crossfade_dialog,
    show_fade_dialog,
    show_normalize_dialog,
    show_trim_dialog,
)
from ui.ui_utils import PADDING_MEDIUM, PADDING_SMALL


# Сигнатура коллбека: принимает готовую операцию или dict с параметрами.
# Возможные значения:
#   - AudioOperation (TrimOperation, FadeOperation, NormalizeOperation)
#   - dict {"kind": "crossfade", ...}
#   - dict {"kind": "convert",   "target_format": ...}
OperationCallback = Callable[[object], None]

# Поставщики контекста для диалогов: вызываются в момент клика и
# возвращают актуальные данные. Главное окно передаёт сюда лямбды/методы.
# - get_track_duration: длительность текущего файла, нужна для границ
#   ползунка обрезки и для валидации длительности fade.
# - get_crossfade_context: список доступных файлов и предвыбранные пути.
# - get_path_duration: длительность произвольного файла по пути, нужна
#   диалогу склейки для inline-валидации длительности кроссфейда.
TrackDurationProvider = Callable[[], float]
CrossfadeContextProvider = Callable[[], Tuple[List[Tuple[str, str]], List[str]]]
PathDurationProvider = Callable[[str], float]


class OperationsPanel(ctk.CTkFrame):
    """
    Панель операций редактирования.

    Кнопки на панели:
    - Обрезка               — открывает диалог TrimOperation
    - Fade-in / Fade-out    — открывает диалог FadeOperation
    - Нормализация          — открывает диалог NormalizeOperation
    - Склейка с кроссфейдом — открывает диалог выбора треков
    - Конвертация           — открывает диалог выбора формата
    """

    def __init__(
        self,
        parent,
        on_operation_requested: OperationCallback,
        on_convert_requested: Callable[[], None],
        get_track_duration: Optional[TrackDurationProvider] = None,
        get_crossfade_context: Optional[CrossfadeContextProvider] = None,
        get_path_duration: Optional[PathDurationProvider] = None,
    ):
        super().__init__(parent)

        self._on_operation_requested = on_operation_requested
        self._on_convert_requested = on_convert_requested
        # Поставщики контекста: вызываются в момент открытия диалога,
        # чтобы данные были актуальными (а не «замороженными» на момент
        # инициализации панели).
        self._get_track_duration = get_track_duration or (lambda: 0.0)
        self._get_crossfade_context = get_crossfade_context or (lambda: ([], []))
        self._get_path_duration = get_path_duration

        # Список всех кнопок — чтобы массово блокировать/разблокировать
        # при изменении состояния (есть выбранный файл или нет)
        self._action_buttons: list = []

        self._build_ui()
        self.set_enabled(False)   # изначально кнопки заблокированы

    def _build_ui(self) -> None:
        """Построить интерфейс панели."""
        title = ctk.CTkLabel(
            self,
            text="Операции",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        title.pack(anchor="w", padx=PADDING_MEDIUM, pady=(PADDING_MEDIUM, PADDING_SMALL))

        # Сетка кнопок 2×3 — компактнее, чем вертикальный столбец
        grid_frame = ctk.CTkFrame(self, fg_color="transparent")
        grid_frame.pack(fill="x", padx=PADDING_MEDIUM, pady=(0, PADDING_MEDIUM))

        # Конфигурируем колонки сетки на равные доли
        for col in range(3):
            grid_frame.grid_columnconfigure(col, weight=1, uniform="ops")

        # Кнопки операций редактирования
        button_specs = [
            ("Обрезка",              0, 0, self._on_trim_clicked),
            ("Fade-in / Fade-out",   0, 1, self._on_fade_clicked),
            ("Нормализация",         0, 2, self._on_normalize_clicked),
            ("Склейка",              1, 0, self._on_crossfade_clicked),
            ("Конвертация",          1, 1, self._on_convert_clicked),
        ]

        for text, row, col, command in button_specs:
            btn = ctk.CTkButton(
                grid_frame,
                text=text,
                command=command,
                height=40,
            )
            btn.grid(
                row=row, column=col,
                padx=PADDING_SMALL, pady=PADDING_SMALL,
                sticky="ew",
            )
            self._action_buttons.append(btn)

    # --- Обработчики кнопок ---

    def _on_trim_clicked(self) -> None:
        """Открыть диалог настройки обрезки."""
        total_duration = self._get_track_duration()
        operation = show_trim_dialog(self.winfo_toplevel(), total_duration=total_duration)
        if operation is not None:
            self._on_operation_requested(operation)

    def _on_fade_clicked(self) -> None:
        """Открыть диалог настройки fade-операции."""
        total_duration = self._get_track_duration()
        operation = show_fade_dialog(self.winfo_toplevel(), total_duration=total_duration)
        if operation is not None:
            self._on_operation_requested(operation)

    def _on_normalize_clicked(self) -> None:
        """Открыть диалог настройки нормализации."""
        operation = show_normalize_dialog(self.winfo_toplevel())
        if operation is not None:
            self._on_operation_requested(operation)

    def _on_crossfade_clicked(self) -> None:
        """Открыть диалог настройки склейки с кроссфейдом."""
        available_files, preselected_paths = self._get_crossfade_context()
        result = show_crossfade_dialog(
            self.winfo_toplevel(),
            available_files=available_files,
            preselected_paths=preselected_paths,
            get_duration=self._get_path_duration,
        )
        if result is not None:
            self._on_operation_requested(result)

    def _on_convert_clicked(self) -> None:
        """Запросить конвертацию (обрабатывается в главном окне)."""
        self._on_convert_requested()

    # --- Публичный API ---

    def set_enabled(self, enabled: bool) -> None:
        """
        Включить или отключить все кнопки операций.

        :param enabled: True — кнопки активны, False — заблокированы
        """
        new_state = "normal" if enabled else "disabled"
        for button in self._action_buttons:
            button.configure(state=new_state)

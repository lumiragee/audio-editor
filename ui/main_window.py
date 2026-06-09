"""
Главное окно приложения.

MainWindow собирает все панели (список файлов, метаданные, операции),
строку статуса и управляющие элементы сохранения. Координирует
взаимодействие между панелями и ядром (операции, конвертация).

Архитектурно соответствует слою представления (раздел 2.2.1 курсовой):
не содержит бизнес-логики, делегирует обращения к ядру контроллеру
MainController (слой управления, тот же раздел 2.2.1).

Модель работы (отличается от первой версии):
- При выборе файла в списке он читается в память (self._current_audio).
- Операции редактирования применяются к этому объекту in-place;
  диалог сохранения после каждой операции НЕ показывается.
- Метаданные правятся в той же in-memory копии.
- Сохранение — отдельный шаг через кнопку «Сохранить файл»: результат
  пишется в заранее заданную «папку сохранения» (если она настроена)
  под исходным именем файла либо в выбранный пользователем путь.

Поддержка drag-and-drop реализована через библиотеку tkinterdnd2:
её mixin DnDWrapper подмешивается к customtkinter.CTk.
"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk

from core.audiofile import AudioFile
from core.main_controller import MainController
from core.operations import (
    AudioOperation,
    ConvertOperation,
    CrossfadeJoinOperation,
)
from ui.dialogs import _format_timecode, show_convert_dialog
from ui.file_list_panel import FileListPanel
from ui.metadata_panel import MetadataPanel
from ui.operations_panel import OperationsPanel
from ui.ui_utils import (
    APPEARANCE_MODE,
    COLOR_THEME,
    PADDING_MEDIUM,
    PADDING_SMALL,
    WINDOW_DEFAULT_HEIGHT,
    WINDOW_DEFAULT_WIDTH,
    WINDOW_MIN_HEIGHT,
    WINDOW_MIN_WIDTH,
    WINDOW_TITLE,
    get_short_filename,
)


# --- Определение базового класса главного окна ---
#
# customtkinter.CTk сам по себе не поддерживает drag-and-drop, библиотека
# tkinterdnd2 — поддерживает. Подмешиваем DnDWrapper как mixin и
# регистрируем расширение TkDnD после создания корневого Tk.
# Если tkinterdnd2 не установлен — окно создаётся как обычный CTk,
# drag-and-drop просто не работает (но приложение остаётся рабочим).

try:
    from tkinterdnd2 import TkinterDnD

    class _MainWindowBase(TkinterDnD.DnDWrapper, ctk.CTk):
        """Гибрид customtkinter.CTk с поддержкой drag-and-drop."""

        def __init__(self, *args, **kwargs):
            ctk.CTk.__init__(self, *args, **kwargs)
            self.TkdndVersion = TkinterDnD._require(self)

    _DND_AVAILABLE = True

except ImportError:
    _MainWindowBase = ctk.CTk
    _DND_AVAILABLE = False


class MainWindow(_MainWindowBase):
    """
    Главное окно приложения Audio Editor.

    Состоит из трёх панелей: FileListPanel (слева), MetadataPanel
    (правый верх), OperationsPanel (правый низ). Под ними — панель
    сохранения с выбором папки и кнопкой записи на диск.
    """

    def __init__(self):
        super().__init__()

        # Глобальные настройки темы customtkinter
        ctk.set_appearance_mode(APPEARANCE_MODE)
        ctk.set_default_color_theme(COLOR_THEME)

        self.title(WINDOW_TITLE)
        self.geometry(f"{WINDOW_DEFAULT_WIDTH}x{WINDOW_DEFAULT_HEIGHT}")
        self.minsize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)

        # Контроллер — слой управления из раздела 2.2.1 курсовой
        # работы. Через него окно открывает аудиофайлы и обращается
        # к фоновой пакетной обработке; напрямую к ядру окно не ходит.
        self._controller = MainController()

        # Кэш AudioFile для текущего выбранного файла. Операции
        # редактирования мутируют этот объект in-place; ConvertOperation
        # заменяет его на объект целевого формата.
        self._current_audio: Optional[AudioFile] = None

        # Имя файла, под которым результат сохраняется по умолчанию.
        # Берётся из исходного пути в момент выбора файла. После
        # конвертации расширение подменяется на новое.
        self._suggested_basename: Optional[str] = None

        # Папка, куда сохранять результат. Задаётся пользователем через
        # кнопку «Папка сохранения». Если None — каждый раз спрашиваем.
        self._output_dir: Optional[str] = None

        # Флаг «есть несохранённые правки». True после любой операции
        # или ручной правки метаданных, False после сохранения.
        # Используется, чтобы вежливо спросить пользователя перед
        # переключением на другой файл или закрытием окна.
        self._dirty: bool = False

        # Кэш длительностей файлов из списка: путь → секунды. Заполняется
        # лениво при первом запросе (в т.ч. из диалога склейки). Нужен,
        # чтобы валидировать длительность кроссфейда inline в диалоге,
        # не перечитывая mp3/ogg повторно при каждом OK.
        self._duration_cache: Dict[str, float] = {}

        self._build_ui()

        # Корректно обрабатываем закрытие окна (вопрос о несохранённых)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Построение интерфейса
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        """Скомпоновать все панели и виджеты."""
        self.grid_columnconfigure(0, weight=1, minsize=320)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(0, weight=1)

        # --- Панель списка файлов (слева, на всю высоту до save-bar) ---
        self._file_list = FileListPanel(
            self,
            on_selection_changed=self._on_file_selection_changed,
        )
        self._file_list.grid(
            row=0, column=0, rowspan=2,
            sticky="nsew",
            padx=(PADDING_MEDIUM, 0),
            pady=PADDING_MEDIUM,
        )

        # --- Контейнер для правой части ---
        right_frame = ctk.CTkFrame(self, fg_color="transparent")
        right_frame.grid(
            row=0, column=1, rowspan=2,
            sticky="nsew",
            padx=PADDING_MEDIUM, pady=PADDING_MEDIUM,
        )
        right_frame.grid_columnconfigure(0, weight=1)
        right_frame.grid_rowconfigure(0, weight=1)
        right_frame.grid_rowconfigure(1, weight=0)

        self._metadata_panel = MetadataPanel(right_frame)
        self._metadata_panel.grid(row=0, column=0, sticky="nsew", pady=(0, PADDING_MEDIUM))

        self._operations_panel = OperationsPanel(
            right_frame,
            on_operation_requested=self._on_operation_requested,
            on_convert_requested=self._on_convert_requested,
            get_track_duration=self._get_track_duration,
            get_crossfade_context=self._get_crossfade_context,
            get_path_duration=self._get_path_duration,
        )
        self._operations_panel.grid(row=1, column=0, sticky="ew")

        # --- Панель сохранения ---
        self._build_save_bar()

        # --- Строка статуса ---
        self._build_status_bar()

    def _build_save_bar(self) -> None:
        """Панель с выбором папки сохранения и кнопкой записи на диск."""
        save_frame = ctk.CTkFrame(self)
        save_frame.grid(
            row=2, column=0, columnspan=2,
            sticky="ew",
            padx=PADDING_MEDIUM, pady=(0, PADDING_SMALL),
        )

        # Левый блок — настройка папки
        self._choose_dir_button = ctk.CTkButton(
            save_frame,
            text="Папка сохранения...",
            width=170,
            command=self._on_choose_output_dir,
        )
        self._choose_dir_button.pack(side="left", padx=PADDING_MEDIUM, pady=PADDING_SMALL)

        self._output_dir_label = ctk.CTkLabel(
            save_frame,
            text="Папка не выбрана — путь укажете в момент сохранения",
            anchor="w",
            text_color="#aaaaaa",
        )
        self._output_dir_label.pack(side="left", fill="x", expand=True)

        # Правый блок — сама кнопка сохранения. Она же сохраняет
        # метаданные: запись файла всегда идёт вместе с актуальной
        # копией Metadata из MetadataPanel.
        self._save_button = ctk.CTkButton(
            save_frame,
            text="Сохранить файл",
            width=170,
            command=self._on_save_clicked,
            state="disabled",
        )
        self._save_button.pack(side="right", padx=PADDING_MEDIUM, pady=PADDING_SMALL)

    def _build_status_bar(self) -> None:
        """Создать строку статуса в нижней части окна."""
        status_frame = ctk.CTkFrame(self, height=28)
        status_frame.grid(
            row=3, column=0, columnspan=2,
            sticky="ew",
            padx=PADDING_MEDIUM, pady=(0, PADDING_MEDIUM),
        )

        initial_status = "Готов к работе"
        if _DND_AVAILABLE:
            initial_status += "  ·  Можно перетаскивать файлы из проводника"

        self._status_label = ctk.CTkLabel(
            status_frame, text=initial_status, anchor="w",
        )
        self._status_label.pack(side="left", padx=PADDING_MEDIUM)

    # ------------------------------------------------------------------
    # Поставщики контекста для диалогов
    # ------------------------------------------------------------------

    def _get_track_duration(self) -> float:
        """
        Длительность текущего файла в секундах.

        Используется диалогами обрезки и fade для границ ползунков
        и для валидации введённых значений.
        """
        if self._current_audio is None:
            return 0.0
        return float(self._current_audio.duration)

    def _get_crossfade_context(self) -> Tuple[List[Tuple[str, str]], List[str]]:
        """Список всех файлов и предвыбранный (текущий) — для диалога склейки."""
        all_paths = self._file_list.get_all_paths()
        available = [(p, get_short_filename(p, max_length=45)) for p in all_paths]
        selected = self._file_list.get_selected_path()
        preselected = [selected] if selected else []
        return available, preselected

    def _get_path_duration(self, path: str) -> float:
        """
        Вернуть длительность файла в секундах, при первом запросе — открыть
        и закэшировать. Используется диалогом склейки для inline-валидации
        длительности кроссфейда.

        Исключения от open_file контроллера пробрасываются наверх —
        диалог обернёт их в понятный inline-текст и не закроется.
        """
        cached = self._duration_cache.get(path)
        if cached is not None:
            return cached
        # Если открываем текущий выбранный файл — берём длительность из
        # уже прочитанного объекта, не делая повторного декодирования.
        if (
            self._current_audio is not None
            and self._current_audio.path == path
        ):
            duration = float(self._current_audio.duration)
        else:
            audio = self._controller.open_file(path)
            duration = float(audio.duration)
        self._duration_cache[path] = duration
        return duration

    # ------------------------------------------------------------------
    # Обработка выбора файла
    # ------------------------------------------------------------------

    def _on_file_selection_changed(self, path: Optional[str]) -> None:
        """Реакция на смену выбранного файла в списке."""
        # Перед сменой файла предлагаем сохранить, если есть несохранённые
        # правки — иначе они потеряются молча.
        if self._dirty and self._current_audio is not None:
            if not self._confirm_discard_changes():
                # Пользователь передумал — восстанавливаем выделение в списке.
                # Это не идеально (приходится вернуть прежний путь), но
                # FileListPanel здесь без публичного set_selected_path.
                return

        if path is None:
            self._reset_current_file()
            self._set_status("Файл не выбран")
            return

        self._set_status(f"Чтение {os.path.basename(path)}...")
        self.update_idletasks()

        try:
            self._current_audio = self._controller.open_file(path)
        except Exception as error:
            # Файл с правильным расширением, но нечитаемый/повреждённый.
            # Сбрасываем состояние, показываем понятную причину и убираем
            # файл из списка. Приложение продолжает работу.
            self._reset_current_file()
            file_name = os.path.basename(path)
            reason = self._short_reason(error)
            messagebox.showerror(
                "Ошибка чтения",
                f'Не удалось прочитать файл "{file_name}": {reason}',
            )
            self._file_list.remove_path(path)
            self._set_status("Файл не прочитан и удалён из списка")
            return

        self._suggested_basename = os.path.basename(path)
        self._dirty = False

        self._metadata_panel.set_enabled(True)
        self._metadata_panel.load_from_file(self._current_audio)
        self._operations_panel.set_enabled(True)
        self._save_button.configure(state="normal")
        self._update_status_for_current()

    def _reset_current_file(self) -> None:
        """Сбросить состояние «нет выбранного файла»."""
        self._current_audio = None
        self._suggested_basename = None
        self._dirty = False
        self._metadata_panel.load_from_file(None)
        self._metadata_panel.set_enabled(False)
        self._operations_panel.set_enabled(False)
        self._save_button.configure(state="disabled")

    def _update_status_for_current(self) -> None:
        """Обновить строку статуса под текущий self._current_audio."""
        if self._current_audio is None:
            return
        name = self._suggested_basename or os.path.basename(self._current_audio.path)
        dirty_marker = " *" if self._dirty else ""
        self._set_status(
            f"Открыт: {name}{dirty_marker} — "
            f"{self._current_audio.format}, "
            f"{_format_timecode(self._current_audio.duration)}, "
            f"{self._current_audio.sample_rate} Гц, "
            f"{self._current_audio.channels} канал(а/ов)"
        )

    # ------------------------------------------------------------------
    # Запуск операций редактирования
    # ------------------------------------------------------------------

    def _on_operation_requested(self, payload) -> None:
        """
        Применить операцию к текущему файлу в памяти.

        В payload приходит либо готовая AudioOperation, либо dict
        с описанием составной операции (kind='crossfade'). После
        применения файл НЕ сохраняется на диск — это сделает
        отдельная кнопка «Сохранить файл».
        """
        if self._current_audio is None:
            messagebox.showwarning("Нет файла", "Сначала выберите файл из списка.")
            return

        # Составная операция склейки — нужно прочитать выбранные файлы.
        if isinstance(payload, dict) and payload.get("kind") == "crossfade":
            self._apply_crossfade(payload)
            return

        if not isinstance(payload, AudioOperation):
            messagebox.showerror("Ошибка", "Некорректный формат операции")
            return

        self._apply_operation_in_memory(payload, op_name=type(payload).__name__)

    def _apply_operation_in_memory(
        self,
        operation: AudioOperation,
        op_name: str,
    ) -> None:
        """Применить готовую операцию к self._current_audio in-place."""
        try:
            # Перед операцией редактирования синхронизируем метаданные
            # из UI в объект — иначе пользовательские правки в полях
            # потеряются после, например, нормализации.
            self._metadata_panel.apply_to_metadata(self._current_audio.metadata)

            result = operation.apply(self._current_audio)
            # Большинство операций возвращают тот же объект, но мало ли —
            # уважаем возвращаемое значение.
            if result is not None:
                self._current_audio = result
        except Exception as error:
            messagebox.showerror(
                "Ошибка операции",
                f"Не удалось применить {op_name}:\n{error}",
            )
            return

        self._dirty = True
        # После операции могла поменяться длительность — обновим панель
        # метаданных, чтобы поля синхронизировались с актуальным объектом.
        self._metadata_panel.load_from_file(self._current_audio)
        self._update_status_for_current()

    def _apply_crossfade(self, params: dict) -> None:
        """Собрать и применить CrossfadeJoinOperation."""
        ordered_paths: List[str] = params["ordered_paths"]
        crossfade_seconds: float = params["crossfade_seconds"]
        mode: str = params["mode"]

        if len(ordered_paths) < 2:
            messagebox.showwarning(
                "Недостаточно файлов",
                "Для склейки выберите как минимум два файла в правом списке.",
            )
            return

        # Первый файл в порядке — базовый; остальные «прикрепляются»
        # к нему с кроссфейдом. Базовый перечитываем заново, чтобы
        # не утащить случайные несохранённые правки текущего объекта
        # (поведение для склейки должно быть предсказуемым).
        self._set_status("Чтение файлов для склейки...")
        self.update_idletasks()

        try:
            files = [self._controller.open_file(p) for p in ordered_paths]
        except Exception as error:
            messagebox.showerror(
                "Ошибка чтения",
                f"Не удалось прочитать один из файлов для склейки:\n{error}",
            )
            return

        # Проверку длительности кроссфейда против минимума треков
        # здесь уже не делаем — она выполняется внутри диалога склейки
        # (см. _CrossfadeDialog._build_operation в ui/dialogs.py).
        # До этой точки доходит только валидный набор параметров.
        first = files[0]
        others = files[1:]

        try:
            operation = CrossfadeJoinOperation(
                other_files=others,
                crossfade_seconds=crossfade_seconds,
                mode=mode,
            )
            operation.apply(first)
        except Exception as error:
            messagebox.showerror(
                "Ошибка склейки",
                f"Не удалось склеить файлы:\n{error}",
            )
            return

        # Результат склейки становится текущим in-memory объектом.
        # Имя для сохранения — производное от первого файла, чтобы было
        # ясно, какой трек был «основным».
        self._current_audio = first
        base_name = os.path.basename(ordered_paths[0])
        stem, ext = os.path.splitext(base_name)
        self._suggested_basename = f"{stem}_joined{ext}"
        self._dirty = True
        self._metadata_panel.set_enabled(True)
        self._metadata_panel.load_from_file(self._current_audio)
        self._update_status_for_current()

    def _on_convert_requested(self) -> None:
        """Применить конвертацию к текущему in-memory файлу."""
        if self._current_audio is None:
            messagebox.showwarning("Нет файла", "Сначала выберите файл из списка.")
            return

        params = show_convert_dialog(self)
        if params is None:
            return

        target_format = params["target_format"]
        # Битрейт для сжатых форматов (кбит/с); для wav операция его
        # проигнорирует. .get с дефолтом — на случай старого формата dict.
        bitrate = params.get("bitrate", 192)

        # ConvertOperation требует output_path в конструкторе, но на
        # этом этапе мы файл не пишем — сохраняем через общую кнопку.
        # Передаём заглушку: реальный путь определится при сохранении.
        # Сам apply() путь не использует, только target_format и bitrate.
        placeholder_path = "<deferred>"
        operation = ConvertOperation(
            target_format=target_format,
            output_path=placeholder_path,
            bitrate=bitrate,
        )

        # Синхронизируем правки метаданных из UI перед конвертацией —
        # иначе они потеряются при переносе на новый объект.
        self._metadata_panel.apply_to_metadata(self._current_audio.metadata)

        try:
            new_audio = operation.apply(self._current_audio)
        except Exception as error:
            messagebox.showerror(
                "Ошибка конвертации",
                f"Не удалось конвертировать в {target_format}:\n{error}",
            )
            return

        self._current_audio = new_audio
        # Подменяем расширение в предлагаемом имени файла — пользователь
        # увидит, что результат теперь в новом формате.
        if self._suggested_basename:
            stem, _ = os.path.splitext(self._suggested_basename)
            self._suggested_basename = f"{stem}.{target_format}"

        self._dirty = True
        self._metadata_panel.load_from_file(self._current_audio)
        self._update_status_for_current()

    # ------------------------------------------------------------------
    # Сохранение результата
    # ------------------------------------------------------------------

    def _on_choose_output_dir(self) -> None:
        """Спросить у пользователя папку для сохранения по умолчанию."""
        chosen = filedialog.askdirectory(
            title="Папка для сохранения изменённых файлов",
            initialdir=self._output_dir or os.path.expanduser("~"),
        )
        if not chosen:
            return
        self._output_dir = chosen
        # Длинный путь обрезаем в отображении, полное значение остаётся
        # в self._output_dir.
        display = chosen
        if len(display) > 60:
            display = "..." + display[-57:]
        self._output_dir_label.configure(
            text=f"Папка: {display}",
            text_color="#cccccc",
        )

    def _on_save_clicked(self) -> None:
        """Сохранить текущий in-memory файл на диск."""
        if self._current_audio is None:
            return

        # Применяем актуальные значения полей метаданных к объекту
        # перед записью — иначе свежие правки не попадут в файл.
        self._metadata_panel.apply_to_metadata(self._current_audio.metadata)

        output_path = self._resolve_output_path()
        if not output_path:
            return

        try:
            self._current_audio.write(output_path)
        except Exception as error:
            messagebox.showerror(
                "Ошибка записи",
                f"Не удалось сохранить:\n{output_path}\n\n{error}",
            )
            return

        # Обновляем путь объекта на новый — последующие операции
        # будут работать «вокруг» уже сохранённой версии. Кэш
        # длительностей по этому пути инвалидируем: файл на диске
        # теперь содержит новую звуковую дорожку.
        self._current_audio.path = output_path
        self._duration_cache.pop(output_path, None)
        self._dirty = False
        self._update_status_for_current()
        messagebox.showinfo("Готово", f"Файл сохранён:\n{output_path}")

    def _resolve_output_path(self) -> Optional[str]:
        """
        Определить путь для сохранения.

        - Если задана папка сохранения — собираем путь из неё и
          исходного имени файла; при коллизии спрашиваем подтверждение
          перезаписи.
        - Если папка не задана — открываем asksaveasfilename с
          предложенным именем (без суффиксов вроде _edited).
        """
        base_name = self._suggested_basename or os.path.basename(self._current_audio.path)

        if self._output_dir:
            target = os.path.join(self._output_dir, base_name)
            # Если в качестве папки сохранения пользователь выбрал ту же
            # папку, что и у исходного файла, — мы рискуем перезаписать
            # оригинал. Спрашиваем явно.
            if os.path.exists(target):
                overwrite = messagebox.askyesno(
                    "Файл существует",
                    f"Файл уже существует:\n{target}\n\nПерезаписать?",
                )
                if not overwrite:
                    # Откатываемся к диалогу — пусть пользователь выберет
                    # другое имя/папку.
                    return self._ask_save_as(base_name)
            return target

        return self._ask_save_as(base_name)

    def _ask_save_as(self, suggested_name: str) -> Optional[str]:
        """Стандартный диалог «Сохранить как» с предложенным именем."""
        _, ext = os.path.splitext(suggested_name)
        initial_dir = os.path.dirname(self._current_audio.path) if self._current_audio else ""
        chosen = filedialog.asksaveasfilename(
            title="Сохранить как",
            defaultextension=ext or "",
            initialfile=suggested_name,
            initialdir=initial_dir,
        )
        return chosen or None

    # ------------------------------------------------------------------
    # Закрытие / переключение с несохранёнными правками
    # ------------------------------------------------------------------

    def _confirm_discard_changes(self) -> bool:
        """
        Спросить у пользователя, что делать с несохранёнными правками.

        Возвращает True, если можно продолжать (изменения отбрасываются
        либо были сохранены), False — если пользователь передумал.
        """
        choice = messagebox.askyesnocancel(
            "Несохранённые изменения",
            "В текущем файле есть несохранённые изменения.\n"
            "Сохранить их перед переключением?",
        )
        if choice is None:
            return False
        if choice:
            self._on_save_clicked()
            # Если по какой-то причине сохранение не прошло, _dirty
            # останется True — считаем это «не подтверждено».
            return not self._dirty
        # «Нет» — отбрасываем
        return True

    def _on_close(self) -> None:
        """Обработчик закрытия окна с проверкой несохранённого."""
        if self._dirty:
            if not self._confirm_discard_changes():
                return
        self.destroy()

    # ------------------------------------------------------------------
    # Вспомогательные методы
    # ------------------------------------------------------------------

    def _set_status(self, message: str) -> None:
        """Установить текст в строке статуса."""
        self._status_label.configure(text=message)

    @staticmethod
    def _short_reason(error: Exception) -> str:
        """
        Сформировать краткую причину ошибки для показа пользователю.

        Берёт первую строку текста исключения и при необходимости
        укорачивает её. Если у исключения пустое сообщение —
        возвращает имя его класса. Это бережёт messagebox от
        многострочных «простыней» (например, вывода FFmpeg).

        :param error: пойманное исключение
        :return: одна короткая строка с причиной
        """
        text = str(error).strip()
        if not text:
            return type(error).__name__
        first_line = text.splitlines()[0]
        max_len = 200
        if len(first_line) > max_len:
            first_line = first_line[:max_len - 1] + "…"
        return first_line

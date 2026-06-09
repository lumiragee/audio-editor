"""
Панель списка загруженных файлов (левая часть главного окна).

Хранит и отображает список путей к открытым файлам. Поддерживает
выбор активного файла (одного), добавление двумя способами:
1) через диалог открытия (кнопка «+ Добавить»);
2) через перетаскивание файлов из проводника (drag-and-drop) —
   реализовано через библиотеку tkinterdnd2.

При смене выбранного файла вызывается коллбек on_selection_changed,
который передаётся извне (главным окном). Это позволяет MetadataPanel
и OperationsPanel обновлять своё содержимое под текущий файл.
"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable, List, Optional

import customtkinter as ctk

from ui.ui_utils import (
    OPEN_FILE_TYPES,
    PADDING_MEDIUM,
    PADDING_SMALL,
    SUPPORTED_EXTENSIONS,
    format_file_size,
    get_file_size,
    get_short_filename,
)


# Сигнатура коллбека: принимает путь к выбранному файлу
# или None, если выбор сброшен.
SelectionCallback = Callable[[Optional[str]], None]


class FileListPanel(ctk.CTkFrame):
    """
    Панель списка файлов.

    Внутреннее состояние:
    - _file_paths: список путей в порядке добавления
    - _selected_path: путь к текущему выбранному файлу

    Слушатели:
    - on_selection_changed: вызывается при смене выбранного файла
    """

    def __init__(self, parent, on_selection_changed: SelectionCallback):
        super().__init__(parent)

        self._file_paths: List[str] = []
        self._selected_path: Optional[str] = None
        self._on_selection_changed = on_selection_changed

        self._build_toolbar()
        self._build_list()
        self._setup_drag_and_drop()

    # --- Построение UI ---

    def _build_toolbar(self) -> None:
        """Создать панель кнопок над списком."""
        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", padx=PADDING_MEDIUM, pady=(PADDING_MEDIUM, PADDING_SMALL))

        title = ctk.CTkLabel(
            toolbar,
            text="Файлы",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        title.pack(side="left")

        self._remove_button = ctk.CTkButton(
            toolbar,
            text="Удалить",
            width=80,
            command=self._on_remove_clicked,
            state="disabled",
        )
        self._remove_button.pack(side="right", padx=(PADDING_SMALL, 0))

        self._add_button = ctk.CTkButton(
            toolbar,
            text="+ Добавить",
            width=100,
            command=self._on_add_clicked,
        )
        self._add_button.pack(side="right")

    def _build_list(self) -> None:
        """
        Создать виджет списка файлов с прокруткой и плейсхолдер пустого
        состояния.

        Контейнер списка делаем прозрачным, а сам tk.Listbox с его
        тёмным фоном — скрываем через pack_forget(), когда файлов нет.
        Тогда пустое состояние выглядит так же, как у пустой панели
        метаданных — текст на общем фоне без «карточки».
        """
        list_frame = ctk.CTkFrame(self, fg_color="transparent")
        list_frame.pack(
            fill="both", expand=True,
            padx=PADDING_MEDIUM, pady=(0, PADDING_MEDIUM),
        )

        # customtkinter не имеет встроенного listbox, поэтому используем
        # стандартный tk.Listbox внутри ctk-фрейма. Цвета подбираем
        # под тёмную тему вручную.
        self._listbox = tk.Listbox(
            list_frame,
            bg="#2b2b2b",
            fg="#ffffff",
            selectbackground="#1f6aa5",
            selectforeground="#ffffff",
            font=("Segoe UI", 11),
            relief="flat",
            highlightthickness=0,
            activestyle="none",
        )
        self._listbox.bind("<<ListboxSelect>>", self._on_listbox_select)

        self._scrollbar = ctk.CTkScrollbar(list_frame, command=self._listbox.yview)
        self._listbox.config(yscrollcommand=self._scrollbar.set)

        # Сохраняем ссылку на frame для регистрации drop-target в _setup_drag_and_drop
        self._list_frame = list_frame

        # Плейсхолдер пустого списка — группа из двух подписей. Сидит
        # на прозрачном list_frame, выровнен по центру через place().
        self._empty_hint = ctk.CTkFrame(list_frame, fg_color="transparent")

        heading = ctk.CTkLabel(
            self._empty_hint,
            text="Список пуст",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#9aa0a6",
        )
        heading.pack(pady=(0, PADDING_SMALL))

        hint = ctk.CTkLabel(
            self._empty_hint,
            text=(
                "Перетащите аудиофайлы сюда\n"
                "из проводника\n"
                "или нажмите «+ Добавить» сверху"
            ),
            font=ctk.CTkFont(size=12),
            text_color="#6f7378",
            justify="center",
        )
        hint.pack()

        # Изначально файлов нет — показываем подсказку, listbox скрыт.
        self._show_empty_state(True)

    def _show_empty_state(self, empty: bool) -> None:
        """
        Переключить вид панели между «пусто» и «есть файлы».

        В пустом состоянии скрываем listbox со скроллбаром (вместе
        с их тёмным фоном) и показываем по центру текстовую подсказку.
        Иначе — наоборот.
        """
        if empty:
            self._listbox.pack_forget()
            self._scrollbar.pack_forget()
            self._empty_hint.place(relx=0.5, rely=0.5, anchor="center")
        else:
            self._empty_hint.place_forget()
            self._listbox.pack(side="left", fill="both", expand=True)
            self._scrollbar.pack(side="right", fill="y")

    def _setup_drag_and_drop(self) -> None:
        """
        Зарегистрировать панель как drop-target для перетаскиваемых файлов.

        Регистрируем сразу несколько мест:
        - сам Listbox (drop точно над списком);
        - обрамляющий frame (drop в области списка, но мимо элементов);
        - вся панель (drop на toolbar и пустоту вокруг).
        Это делает попадание мышью при перетаскивании более терпимым.

        Если tkinterdnd2 не установлен или TkDnD не зарегистрирован
        в Tcl-интерпретаторе (например, главное окно не использует
        DnDWrapper), drag-and-drop тихо отключается, и пользователь
        добавляет файлы через кнопку «+ Добавить».
        """
        try:
            from tkinterdnd2 import DND_FILES
        except ImportError:
            return

        # drop_target_register может выбросить TclError, если в текущем
        # интерпретаторе расширение TkDnD не зарегистрировано
        # (это происходит, если корневой Tk не TkinterDnD.Tk).
        # Защищаемся try/except, чтобы приложение всё равно запустилось.
        targets = [self._listbox, self._list_frame, self]
        for widget in targets:
            try:
                widget.drop_target_register(DND_FILES)
                widget.dnd_bind("<<Drop>>", self._on_files_dropped)
            except (tk.TclError, AttributeError):
                # Регистрация не удалась — пропускаем этот виджет
                pass

    # --- Обработчики событий UI ---

    def _on_add_clicked(self) -> None:
        """Открыть диалог выбора файлов и добавить их в список."""
        paths = filedialog.askopenfilenames(
            title="Выберите аудиофайлы",
            filetypes=OPEN_FILE_TYPES,
        )
        if not paths:
            return

        # Через общий обработчик: валидные добавятся, про файлы
        # неподдерживаемого формата покажется одно суммарное сообщение.
        self._add_paths(list(paths))

    def _on_remove_clicked(self) -> None:
        """Удалить выделенный файл из списка."""
        selection = self._listbox.curselection()
        if not selection:
            return

        index = selection[0]
        self._file_paths.pop(index)
        self._listbox.delete(index)

        self._selected_path = None
        self._remove_button.configure(state="disabled")
        self._on_selection_changed(None)

        # Если в списке снова пусто — вернуть пустое состояние
        if not self._file_paths:
            self._show_empty_state(True)

    def _on_listbox_select(self, _event) -> None:
        """Сработать при смене выделения в списке."""
        selection = self._listbox.curselection()
        if not selection:
            return

        index = selection[0]
        if 0 <= index < len(self._file_paths):
            self._selected_path = self._file_paths[index]
            self._remove_button.configure(state="normal")
            self._on_selection_changed(self._selected_path)

    def _on_files_dropped(self, event) -> None:
        """
        Обработать событие drag-and-drop файлов в панель.

        tkdnd передаёт пути в специальном формате: для путей с пробелами
        путь заключается в фигурные скобки, разделитель между путями —
        пробел. Метод self.tk.splitlist корректно разбирает этот формат.
        """
        try:
            raw_paths = self.tk.splitlist(event.data)
        except Exception:
            # Если splitlist не справился — пробуем одним путём
            raw_paths = [event.data]

        cleaned_paths: List[str] = []
        for raw_path in raw_paths:
            # На macOS пути могут приходить с префиксом file://
            cleaned_path = raw_path
            if cleaned_path.startswith("file://"):
                cleaned_path = cleaned_path[len("file://"):]
            # Нормализуем разделители для текущей ОС
            cleaned_path = os.path.normpath(cleaned_path)
            cleaned_paths.append(cleaned_path)

        # Через общий обработчик: валидные добавятся, про отклонённые
        # по формату покажется одно суммарное сообщение.
        added_count = self._add_paths(cleaned_paths)

        # Возвращаем строку статуса для tkdnd (стандартный протокол)
        return "copy" if added_count > 0 else "none"

    # --- Добавление набора файлов с проверкой формата ---

    def _add_paths(self, paths: List[str]) -> int:
        """
        Добавить набор файлов, отфильтровав неподдерживаемые форматы.

        Валидные файлы добавляются в список. Файлы с расширением вне
        .mp3/.ogg/.wav собираются отдельно, и про них показывается одно
        суммарное сообщение — чтобы при перетаскивании нескольких файлов
        не возникало по диалогу на каждый отклонённый.

        :param paths: список путей к файлам (уже очищенных от префиксов)
        :return: число фактически добавленных файлов
        """
        added_count = 0
        unsupported: List[str] = []

        for path in paths:
            # Несуществующие пути молча пропускаем — это не вопрос «формата»
            if not os.path.isfile(path):
                continue
            # Неподдерживаемое расширение — копим для суммарного сообщения
            if not path.lower().endswith(SUPPORTED_EXTENSIONS):
                unsupported.append(path)
                continue
            if self.add_file(path):
                added_count += 1

        if unsupported:
            self._show_unsupported_message(unsupported)

        return added_count

    def _show_unsupported_message(self, paths: List[str]) -> None:
        """
        Показать сообщение о файлах неподдерживаемого формата.

        Для одного файла указывается его расширение, для нескольких —
        перечисляются имена. В обоих случаях напоминаем, какие форматы
        поддерживаются.

        :param paths: пути к отклонённым файлам (минимум один)
        """
        if len(paths) == 1:
            ext = os.path.splitext(paths[0])[1].lower() or "(без расширения)"
            text = (
                f"Формат файла не поддерживается: {ext}.\n"
                "Поддерживаются MP3, OGG и WAV."
            )
        else:
            names = "\n".join(f"• {os.path.basename(p)}" for p in paths)
            text = (
                "Эти файлы имеют неподдерживаемый формат и не были "
                f"добавлены:\n{names}\n\n"
                "Поддерживаются MP3, OGG и WAV."
            )
        messagebox.showwarning("Неподдерживаемый формат", text)

    # --- Публичный API ---

    def add_file(self, path: str) -> bool:
        """
        Добавить файл в список.

        Проверяет существование, поддерживаемое расширение и отсутствие
        дубликата. Возвращает True, если файл был добавлен.

        :param path: полный путь к файлу
        :return: True, если файл добавлен; False, если пропущен
        """
        if not os.path.isfile(path):
            return False
        if not path.lower().endswith(SUPPORTED_EXTENSIONS):
            return False
        if path in self._file_paths:
            return False

        self._file_paths.append(path)

        display_name = get_short_filename(path, max_length=45)
        size_str = format_file_size(get_file_size(path))
        self._listbox.insert("end", f"{display_name}    ({size_str})")

        # Появился первый файл — переключаемся в «есть содержимое»
        self._show_empty_state(False)

        return True

    def get_selected_path(self) -> Optional[str]:
        """Получить путь к текущему выбранному файлу."""
        return self._selected_path

    def get_all_paths(self) -> List[str]:
        """Получить список всех путей в порядке добавления."""
        return list(self._file_paths)

    def remove_path(self, path: str) -> None:
        """
        Удалить файл из списка по его пути.

        Используется главным окном, когда файл не удалось прочитать:
        нечитаемый файл убирается из списка, чтобы не «висел» в нём.
        Если такого пути в списке нет — метод ничего не делает.

        В отличие от обработки кнопки «Удалить», коллбек
        on_selection_changed здесь НЕ вызывается: метод дёргается из
        самого обработчика выбора (главное окно уже сбрасывает своё
        состояние само), и повторный вызов привёл бы к рекурсии.

        :param path: полный путь к удаляемому файлу
        """
        try:
            index = self._file_paths.index(path)
        except ValueError:
            return

        self._file_paths.pop(index)
        self._listbox.delete(index)

        # Если удаляли текущий выбранный файл — сбрасываем выбор
        if self._selected_path == path:
            self._selected_path = None
            self._remove_button.configure(state="disabled")

        # Если список опустел — возвращаем пустое состояние
        if not self._file_paths:
            self._show_empty_state(True)

    def clear(self) -> None:
        """Очистить список файлов."""
        self._file_paths.clear()
        self._listbox.delete(0, "end")
        self._selected_path = None
        self._remove_button.configure(state="disabled")
        self._on_selection_changed(None)
        # Список снова пустой — возвращаем пустое состояние
        self._show_empty_state(True)

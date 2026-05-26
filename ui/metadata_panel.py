"""
Панель редактирования метаданных (правая часть, верхняя половина).

Отображает текстовые поля метаданных текущего выбранного файла
(title, artist, album, year, genre, track_number, comment),
превью обложки и кнопки управления обложкой.

Изменения сохраняются в локальной копии Metadata — реальная запись
в файл происходит при нажатии кнопки «Сохранить» в главном окне.
"""
import io
import os
import tkinter as tk
from tkinter import filedialog
from typing import Optional

import customtkinter as ctk

from core.audiofile import AudioFile
from core.metadata import CoverArt, Metadata
from ui.ui_utils import (
    COVER_PREVIEW_SIZE,
    PADDING_LARGE,
    PADDING_MEDIUM,
    PADDING_SMALL,
)


# Описание полей: внутреннее имя в Metadata → отображаемая подпись
METADATA_FIELDS = [
    ("title",        "Название"),
    ("artist",       "Исполнитель"),
    ("album",        "Альбом"),
    ("year",         "Год"),
    ("genre",        "Жанр"),
    ("track_number", "Номер трека"),
    ("comment",      "Комментарий"),
]


class MetadataPanel(ctk.CTkFrame):
    """
    Панель редактирования метаданных.

    Жизненный цикл:
    1. load_from_file(audio_file) — заполнить поля из объекта AudioFile
    2. Пользователь редактирует значения в полях ввода
    3. apply_to_metadata(metadata) — записать значения обратно в Metadata
    """

    def __init__(self, parent):
        super().__init__(parent)

        # Виджеты полей ввода — словарь имя_поля → виджет CTkEntry
        self._entries: dict = {}

        # Кнопки управления обложкой (понадобятся для блокировки)
        self._cover_buttons: list = []

        # Плейсхолдер «выберите трек» — отдельный фрейм, который подменяет
        # содержимое панели целиком, пока файл не загружен. Это аккуратнее,
        # чем наложение поверх заблокированных полей.
        self._content: Optional[ctk.CTkFrame] = None
        self._placeholder: Optional[ctk.CTkFrame] = None

        # Текущая обложка (объект CoverArt) и виджет превью
        self._current_cover: Optional[CoverArt] = None
        self._cover_preview: Optional[ctk.CTkLabel] = None
        # Сохраняем ссылку на PhotoImage, чтобы Tk не очистил картинку
        # сборщиком мусора (классическая ловушка с tkinter).
        self._cover_photo = None

        self._build_ui()
        # Изначально файл не выбран — поля заблокированы, показана подсказка
        self.set_enabled(False)

    def _build_ui(self) -> None:
        """Построить интерфейс панели."""
        # Заголовок
        title = ctk.CTkLabel(
            self,
            text="Метаданные",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        title.pack(anchor="w", padx=PADDING_LARGE, pady=(PADDING_MEDIUM, PADDING_SMALL))

        # Основное содержимое — поля метаданных и блок обложки.
        # Видно, когда файл загружен.
        self._content = ctk.CTkFrame(self, fg_color="transparent")

        self._build_fields(self._content)
        self._build_cover_section(self._content)

        # Плейсхолдер — отдельный фрейм с центрированной подсказкой.
        # Видно, когда файл не выбран. Использует pack(expand=True),
        # чтобы текст висел по центру панели, а не лип к верху.
        self._placeholder = ctk.CTkFrame(self, fg_color="transparent")

        # Внутренний контейнер плейсхолдера — центрирует группу из
        # заголовка и подсказки через place(relx=0.5, rely=0.5).
        inner = ctk.CTkFrame(self._placeholder, fg_color="transparent")
        inner.place(relx=0.5, rely=0.5, anchor="center")

        heading = ctk.CTkLabel(
            inner,
            text="Трек не выбран",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#9aa0a6",
        )
        heading.pack(pady=(0, PADDING_SMALL))

        subtitle = ctk.CTkLabel(
            inner,
            text=(
                "Выберите файл из списка слева,\n"
                "чтобы посмотреть и отредактировать метаданные."
            ),
            font=ctk.CTkFont(size=12),
            text_color="#6f7378",
            justify="center",
        )
        subtitle.pack()

    def _build_fields(self, parent) -> None:
        """Создать левую колонку: текстовые поля метаданных."""
        fields_frame = ctk.CTkFrame(parent, fg_color="transparent")
        fields_frame.pack(side="left", fill="both", expand=True)

        for field_name, label_text in METADATA_FIELDS:
            row = ctk.CTkFrame(fields_frame, fg_color="transparent")
            row.pack(fill="x", pady=PADDING_SMALL)

            label = ctk.CTkLabel(row, text=label_text + ":", width=120, anchor="w")
            label.pack(side="left")

            entry = ctk.CTkEntry(row)
            entry.pack(side="left", fill="x", expand=True)
            self._entries[field_name] = entry

    def _build_cover_section(self, parent) -> None:
        """Создать правую колонку: превью обложки и кнопки управления."""
        cover_frame = ctk.CTkFrame(parent, fg_color="transparent")
        cover_frame.pack(side="right", padx=(PADDING_LARGE, 0))

        cover_label = ctk.CTkLabel(cover_frame, text="Обложка:", anchor="w")
        cover_label.pack(anchor="w", pady=(0, PADDING_SMALL))

        # Превью обложки. Изначально показываем заглушку.
        self._cover_preview = ctk.CTkLabel(
            cover_frame,
            text="(нет обложки)",
            width=COVER_PREVIEW_SIZE,
            height=COVER_PREVIEW_SIZE,
            fg_color="#3a3a3a",
            corner_radius=8,
        )
        self._cover_preview.pack(pady=(0, PADDING_SMALL))

        # Кнопки управления обложкой
        buttons_frame = ctk.CTkFrame(cover_frame, fg_color="transparent")
        buttons_frame.pack()

        load_btn = ctk.CTkButton(
            buttons_frame, text="Загрузить", width=85,
            command=self._on_load_cover_clicked,
        )
        load_btn.pack(side="left", padx=(0, PADDING_SMALL))
        self._cover_buttons.append(load_btn)

        remove_btn = ctk.CTkButton(
            buttons_frame, text="Удалить", width=85,
            command=self._on_remove_cover_clicked,
        )
        remove_btn.pack(side="left")
        self._cover_buttons.append(remove_btn)

    # --- Обработчики событий UI ---

    def _on_load_cover_clicked(self) -> None:
        """Открыть диалог выбора изображения для обложки."""
        path = filedialog.askopenfilename(
            title="Выберите изображение для обложки",
            filetypes=[
                ("Изображения", "*.jpg *.jpeg *.png"),
                ("JPEG", "*.jpg *.jpeg"),
                ("PNG", "*.png"),
            ],
        )
        if not path:
            return

        # Читаем файл картинки в байты
        try:
            with open(path, "rb") as f:
                image_data = f.read()
        except OSError:
            return

        # Определяем MIME-тип по расширению
        ext = os.path.splitext(path)[1].lower()
        mime_type = "image/png" if ext == ".png" else "image/jpeg"

        self._current_cover = CoverArt(
            mime_type=mime_type,
            data=image_data,
            description="",
        )
        self._update_cover_preview()

    def _on_remove_cover_clicked(self) -> None:
        """Удалить обложку."""
        self._current_cover = None
        self._update_cover_preview()

    # --- Внутреннее обновление превью ---

    def _update_cover_preview(self) -> None:
        """Обновить виджет превью под текущую обложку."""
        if self._current_cover is None or not self._current_cover.data:
            # Показываем заглушку
            self._cover_preview.configure(image="", text="(нет обложки)")
            self._cover_photo = None
            return

        # Пытаемся декодировать байты как изображение через Pillow.
        # Если Pillow не установлен или картинка повреждена — показываем
        # заглушку с информацией.
        try:
            from PIL import Image, ImageTk
        except ImportError:
            self._cover_preview.configure(
                image="",
                text="(обложка есть,\nPillow не установлен)",
            )
            return

        try:
            image = Image.open(io.BytesIO(self._current_cover.data))
            image.thumbnail(
                (COVER_PREVIEW_SIZE, COVER_PREVIEW_SIZE),
                Image.Resampling.LANCZOS,
            )
            self._cover_photo = ImageTk.PhotoImage(image)
            self._cover_preview.configure(image=self._cover_photo, text="")
        except Exception:
            self._cover_preview.configure(
                image="",
                text="(не удалось\nпоказать обложку)",
            )

    # --- Публичный API ---

    def load_from_file(self, audio_file: Optional[AudioFile]) -> None:
        """
        Заполнить поля из метаданных AudioFile.

        :param audio_file: открытый файл или None для очистки панели
        """
        if audio_file is None:
            self._clear_fields()
            self._current_cover = None
            self._update_cover_preview()
            return

        metadata = audio_file.metadata
        for field_name, _ in METADATA_FIELDS:
            value = getattr(metadata, field_name, "") or ""
            entry = self._entries[field_name]
            entry.delete(0, "end")
            entry.insert(0, value)

        self._current_cover = metadata.cover_art
        self._update_cover_preview()

    def apply_to_metadata(self, metadata: Metadata) -> None:
        """
        Записать значения из полей UI обратно в объект Metadata.

        :param metadata: объект метаданных для обновления
        """
        for field_name, _ in METADATA_FIELDS:
            value = self._entries[field_name].get()
            setattr(metadata, field_name, value)

        metadata.cover_art = self._current_cover

    def _clear_fields(self) -> None:
        """Очистить все поля ввода."""
        for entry in self._entries.values():
            entry.delete(0, "end")

    def set_enabled(self, enabled: bool) -> None:
        """
        Переключить панель между «есть файл» и «файл не выбран».

        Реализовано подменой целого фрейма (а не наложением поверх
        заблокированных полей) — это даёт чистый внешний вид без
        просвечивающего «полупустого» содержимого.

        :param enabled: True — показать поля метаданных и обложку;
                        False — показать центрированную подсказку
        """
        # Технически отдельно блокировать поля уже не обязательно:
        # их в этом режиме нет на экране. Но оставляем — на случай
        # программного обращения извне.
        state = "normal" if enabled else "disabled"
        for entry in self._entries.values():
            entry.configure(state=state)
        for button in self._cover_buttons:
            button.configure(state=state)

        if self._content is None or self._placeholder is None:
            return

        if enabled:
            self._placeholder.pack_forget()
            self._content.pack(
                fill="both", expand=True,
                padx=PADDING_LARGE, pady=(0, PADDING_MEDIUM),
            )
        else:
            self._content.pack_forget()
            self._placeholder.pack(
                fill="both", expand=True,
                padx=PADDING_LARGE, pady=(0, PADDING_MEDIUM),
            )

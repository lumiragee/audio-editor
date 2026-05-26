"""
Модели метаданных аудиофайла.

Metadata — универсальное представление, не зависящее от формата.
При записи в файл оно конвертируется в специфичную систему тегов:
ID3v2 для MP3, Vorbis Comments для OGG, RIFF INFO для WAV.

CoverArt — обложка альбома (изображение в JPEG или PNG).
"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class CoverArt:
    """
    Обложка альбома.

    Хранит бинарные данные изображения и MIME-тип.
    """
    mime_type: str = "image/jpeg"   # MIME-тип изображения (image/jpeg или image/png)
    data: bytes = b""               # бинарные данные изображения
    description: str = ""           # описание (как правило, пустое)


@dataclass
class Metadata:
    """
    Метаданные аудиофайла.

    Универсальное представление, независимое от формата хранения.
    """
    title: str = ""           # название трека
    artist: str = ""          # исполнитель
    album: str = ""           # альбом
    year: str = ""            # год выпуска (как строка для поддержки '2023' и '2023-05')
    genre: str = ""           # жанр
    track_number: str = ""    # номер трека (как строка для поддержки '1/12')
    comment: str = ""         # комментарий
    cover_art: Optional[CoverArt] = None  # обложка

    def is_empty(self) -> bool:
        """
        Проверить, нет ли значимых данных в метаданных.

        :return: True, если все поля пусты и обложка отсутствует
        """
        return (
            not self.title
            and not self.artist
            and not self.album
            and not self.year
            and not self.genre
            and not self.track_number
            and not self.comment
            and self.cover_art is None
        )

    def __repr__(self) -> str:
        parts = []
        if self.title:
            parts.append(f"title='{self.title}'")
        if self.artist:
            parts.append(f"artist='{self.artist}'")
        if self.album:
            parts.append(f"album='{self.album}'")
        if self.year:
            parts.append(f"year='{self.year}'")
        if self.cover_art is not None:
            parts.append(f"cover_art=<{len(self.cover_art.data)} bytes>")
        return f"Metadata({', '.join(parts)})"

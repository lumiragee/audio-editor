"""
Собственный парсер Vorbis Comments — системы метаданных
формата OGG Vorbis.

Реализует чтение метаданных напрямую с байтового уровня файла.
В отличие от ID3v2, Vorbis Comments структурно проще:
все строки в UTF-8, формат поля — "FIELD=value".

Сложность не в самом формате комментариев, а в навигации
по OGG-контейнеру (страницы со своими заголовками, packets,
гранулярные позиции). Для упрощения парсер ищет начало пакета
vorbis_comment в первых страницах файла.

Согласно спецификации Vorbis I (Xiph.Org), пакет vorbis_comment —
это второй пакет в Vorbis-потоке (первый — vorbis_identification,
третий — vorbis_setup). Он начинается с байта 0x03 и сигнатуры
"vorbis".
"""
import struct
from typing import Optional

from core.metadata import Metadata


# Сигнатура начала пакета vorbis_comment: 0x03 + "vorbis"
VORBIS_COMMENT_HEADER = b"\x03vorbis"

# Соответствие имён полей Vorbis Comments и атрибутов Metadata.
# Имена в стандарте Vorbis регистронезависимые; сравниваем в верхнем.
VORBIS_FIELD_MAP = {
    "TITLE": "title",
    "ARTIST": "artist",
    "ALBUM": "album",
    "DATE": "year",
    "GENRE": "genre",
    "TRACKNUMBER": "track_number",
    "COMMENT": "comment",
    "DESCRIPTION": "comment",
}


def parse_vorbis_comments(file_path: str) -> Optional[Metadata]:
    """
    Прочитать метаданные Vorbis Comments из OGG-файла.

    :param file_path: путь к OGG-файлу
    :return: объект Metadata или None, если пакет vorbis_comment
             не найден в начале файла
    """
    # Читаем первые 64 КБ файла — пакет vorbis_comment обычно
    # располагается в самом начале и редко превышает несколько КБ
    with open(file_path, "rb") as f:
        data = f.read(65536)

    # Находим сигнатуру пакета vorbis_comment
    comment_start = data.find(VORBIS_COMMENT_HEADER)
    if comment_start == -1:
        return None

    # Сдвигаемся к payload пакета (после 7-байтовой сигнатуры)
    cursor = comment_start + len(VORBIS_COMMENT_HEADER)
    return _parse_comment_packet(data, cursor)


def _parse_comment_packet(data: bytes, cursor: int) -> Optional[Metadata]:
    """
    Разобрать payload пакета vorbis_comment.

    Структура пакета (после сигнатуры):
        uint32_le  длина vendor-строки
        bytes      vendor-строка в UTF-8
        uint32_le  количество комментариев N
        для каждого из N комментариев:
            uint32_le  длина строки комментария
            bytes      строка вида "FIELD=value" в UTF-8

    :param data: содержимое начала файла
    :param cursor: позиция, с которой начинается vendor-секция
    :return: заполненный объект Metadata или None при ошибке формата
    """
    metadata = Metadata()

    # vendor-строка — название кодировщика. Мы её не используем,
    # но пропустить надо.
    if cursor + 4 > len(data):
        return None
    vendor_length = struct.unpack("<I", data[cursor:cursor + 4])[0]
    cursor += 4

    if cursor + vendor_length > len(data):
        return None
    cursor += vendor_length   # пропускаем содержимое vendor-строки

    # Количество комментариев
    if cursor + 4 > len(data):
        return None
    comment_count = struct.unpack("<I", data[cursor:cursor + 4])[0]
    cursor += 4

    # Читаем все комментарии
    for _ in range(comment_count):
        if cursor + 4 > len(data):
            break

        comment_length = struct.unpack("<I", data[cursor:cursor + 4])[0]
        cursor += 4

        if cursor + comment_length > len(data):
            break

        comment_bytes = data[cursor:cursor + comment_length]
        cursor += comment_length

        _process_comment(metadata, comment_bytes)

    return metadata


def _process_comment(metadata: Metadata, comment_bytes: bytes) -> None:
    """
    Разобрать одну строку комментария "FIELD=value" и записать в Metadata.

    :param metadata: объект, который заполняем
    :param comment_bytes: байты строки комментария в UTF-8
    """
    try:
        comment_text = comment_bytes.decode("utf-8", errors="replace")
    except UnicodeDecodeError:
        return

    # Разделяем на имя и значение по первому символу =
    equals_pos = comment_text.find("=")
    if equals_pos == -1:
        return

    field_name = comment_text[:equals_pos].upper()   # имена регистронезависимы
    field_value = comment_text[equals_pos + 1:]

    if field_name in VORBIS_FIELD_MAP:
        attr_name = VORBIS_FIELD_MAP[field_name]
        setattr(metadata, attr_name, field_value)
